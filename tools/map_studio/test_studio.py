"""Unit and integration tests for WatMap Studio (runs on isolated temp copies)."""

from __future__ import annotations

import json
import shutil
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path

from tools.map_studio.mcp_core import MCPDispatcher
from tools.map_studio.server import create_server
from tools.map_studio.store import MapStudioStore

REPO_DATA_DIR = Path(__file__).resolve().parents[2] / "assets" / "data"


class TestMapStudioStoreReadOnly(unittest.TestCase):
    def setUp(self) -> None:
        self.store = MapStudioStore(REPO_DATA_DIR)

    def test_loads_real_campus_data_and_routes(self) -> None:
        summary = self.store.get_summary()
        self.assertEqual(summary["buildings_count"], 64)
        self.assertGreaterEqual(summary["locations_count"], 848)
        self.assertGreaterEqual(summary["paths_count"], 1365)
        self.assertGreaterEqual(summary["floor_plans_count"], 3)

        mc_dc_snowy = self.store.find_route("MC", "DC", weather="snowy")
        mc_dc_sunny = self.store.find_route("MC", "DC", weather="sunny")
        self.assertTrue(mc_dc_snowy["found"])
        self.assertTrue(mc_dc_sunny["found"])
        self.assertGreater(mc_dc_snowy["total_meters"], 0)
        self.assertGreater(mc_dc_snowy["total_seconds"], 0)
        self.assertIn("TUNNEL", [s["path_type"] for s in mc_dc_snowy["segments"]])
        self.assertIn("BRIDGE", [s["path_type"] for s in mc_dc_snowy["segments"]])
        self.assertIn("INSIDE", [s["path_type"] for s in mc_dc_snowy["segments"]])

        qnc_b1 = self.store.find_route("QNC", "B1", weather="snowy")
        self.assertTrue(qnc_b1["found"])
        self.assertEqual(qnc_b1["route_issues"], [])
        self.assertNotIn("B2-F2", [s["loc_b"]["name"] for s in qnc_b1["segments"]])

        # Indoor B1 room-to-room cross-floor routing via elevator/stairs
        b1_168 = next(l for l in self.store.locations if l["name"] == "B1-F1-R168")
        b1_370 = next(l for l in self.store.locations if l["name"] == "B1-F3-R370")
        b1_indoor = self.store.find_route_locations(b1_168["id"], b1_370["id"], weather="snowy")
        self.assertTrue(b1_indoor["found"])
        self.assertGreater(b1_indoor["total_meters"], 0)
        self.assertGreater(b1_indoor["stairs_count"], 0)
        self.assertTrue(
            any(s["path_type"] in ("STAIRS", "ELEVATOR") for s in b1_indoor["segments"])
        )

        # PAC has zero direct OUTSIDE edges and exits through SLC
        pac_id = next(b["id"] for b in self.store.buildings if b["name"] == "PAC")
        pac_lids = {l["id"] for l in self.store.locations if l.get("building_id") == pac_id}
        self.assertEqual(
            [
                p
                for p in self.store.paths
                if p["path_type"] == "OUTSIDE"
                and (p["loc_a_id"] in pac_lids or p["loc_b_id"] in pac_lids)
            ],
            [],
        )
        pac_transit_sunny = self.store.find_route("PAC", "TRANSIT", weather="sunny")
        self.assertTrue(pac_transit_sunny["found"])
        self.assertIn("SLC", pac_transit_sunny["steps"][1]["highlight"])

        # Confirmed tunnels: EV1<->HH and E2<->RCH<->DWE
        ev1_hh = self.store.find_route("EV1", "HH", weather="snowy")
        self.assertTrue(ev1_hh["found"])
        self.assertIn("TUNNEL", [s["path_type"] for s in ev1_hh["segments"]])

        e2_rch = self.store.find_route("E2", "RCH", weather="snowy")
        self.assertTrue(e2_rch["found"])
        self.assertIn("TUNNEL", [s["path_type"] for s in e2_rch["segments"]])

        rch_dwe = self.store.find_route("RCH", "DWE", weather="snowy")
        self.assertTrue(rch_dwe["found"])
        self.assertIn("TUNNEL", [s["path_type"] for s in rch_dwe["segments"]])

        # Arbitrary point-to-point routing with dynamic edge-snapping
        pt_route = self.store.find_route_points(43.4724, -80.5446, 43.4703, -80.5407, weather="sunny")
        self.assertTrue(pt_route["found"])
        self.assertGreater(pt_route["total_meters"], 0)
        self.assertTrue(any("snap-" in seg["path_id"] for seg in pt_route["segments"]))

        # Mid-edge snap & same-edge direct walk check
        long_edge = next(
            p
            for p in self.store.paths
            if p["path_type"] == "OUTSIDE"
            and self.store._path_meters(
                p,
                next(l for l in self.store.locations if l["id"] == p["loc_a_id"]),
                next(l for l in self.store.locations if l["id"] == p["loc_b_id"]),
            )
            > 35.0
        )
        la = next(l for l in self.store.locations if l["id"] == long_edge["loc_a_id"])
        lb = next(l for l in self.store.locations if l["id"] == long_edge["loc_b_id"])
        pts = self.store._path_points(long_edge, la, lb)
        p1 = [pts[0][0] * 0.75 + pts[-1][0] * 0.25, pts[0][1] * 0.75 + pts[-1][1] * 0.25]
        p2 = [pts[0][0] * 0.25 + pts[-1][0] * 0.75, pts[0][1] * 0.25 + pts[-1][1] * 0.75]
        same_edge = self.store.find_route_points(p1[0], p1[1], p2[0], p2[1], weather="sunny")
        self.assertTrue(same_edge["found"])
        self.assertGreater(same_edge["total_meters"], 0)

    def test_diagnostics_reports_zero_errors_and_zero_warnings(self) -> None:
        diag = self.store.run_diagnostics()
        self.assertEqual(diag["total"], 0)
        self.assertEqual(diag["severity_counts"].get("error", 0), 0)
        self.assertEqual(diag["severity_counts"].get("warning", 0), 0)
        self.assertEqual(diag["severity_counts"].get("info", 0), 0)


class TestMapStudioMutationsAndMCP(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.tmp_dir = Path(self.tmp.name)
        for name in ("buildings.json", "locations.json", "paths.json", "floor_plans.json"):
            if (REPO_DATA_DIR / name).exists():
                shutil.copy2(REPO_DATA_DIR / name, self.tmp_dir / name)
        self.store = MapStudioStore(self.tmp_dir)
        self.events: list[tuple[str, dict]] = []
        self.mcp = MCPDispatcher(
            self.store, on_event=lambda et, pl: self.events.append((et, pl))
        )

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_crud_split_dedup_and_undo(self) -> None:
        # Add & split a synthetic path into INSIDE -> BRIDGE -> INSIDE
        loc_a = self.store.add_location("TEST-PORTAL-A", 43.4710, -80.5440, floor=1, building="QNC")
        loc_b = self.store.add_location("TEST-PORTAL-B", 43.4713, -80.5443, floor=1, building="B2")
        synthetic = self.store.add_path(
            loc_a["id"],
            loc_b["id"],
            "BRIDGE",
            waypoints=[[43.4711, -80.5441], [43.4712, -80.5442]],
        )
        split_res = self.store.split_path(
            path_id=synthetic["id"],
            split_points=synthetic["waypoints"],
            segment_types=["INSIDE", "BRIDGE", "INSIDE"],
        )
        self.assertEqual(len(split_res["created_locations"]), 2)
        self.assertEqual(
            [p["path_type"] for p in split_res["created_paths"]],
            ["INSIDE", "BRIDGE", "INSIDE"],
        )

        # Update path type
        first_seg = split_res["created_paths"][0]
        updated_path = self.store.update_path(first_seg["id"], path_type="BRIEFLY_OUTSIDE")
        self.assertEqual(updated_path["path_type"], "BRIEFLY_OUTSIDE")

        # Duplicate STAIRS detection + removal + undo
        b1_locs = self.store.list_locations(building="B1")
        self.assertGreaterEqual(len(b1_locs), 2)
        self.store.add_path(b1_locs[0]["id"], b1_locs[1]["id"], "STAIRS", building="B1")
        self.store.add_path(b1_locs[1]["id"], b1_locs[0]["id"], "STAIRS", building="B1")
        dry = self.store.deduplicate_paths(path_type="STAIRS", dry_run=True)
        self.assertEqual(dry["duplicate_count"], 1)
        applied = self.store.deduplicate_paths(path_type="STAIRS", dry_run=False)
        self.assertEqual(applied["duplicate_count"], 1)
        self.assertEqual(
            self.store.deduplicate_paths(path_type="STAIRS", dry_run=True)["duplicate_count"],
            0,
        )

        # Undo restores deduplicated path
        self.store.undo()
        self.assertEqual(
            self.store.deduplicate_paths(path_type="STAIRS", dry_run=True)["duplicate_count"],
            1,
        )

        # Delete building cascade
        del_bldg = self.store.delete_building("QNC", cascade=True)
        self.assertEqual(del_bldg["deleted_building"]["name"], "QNC")
        self.assertGreater(len(del_bldg["deleted_location_ids"]), 0)

        # Cascade delete location
        loc_out = self.store.add_location("TEST-OUT", 43.4715, -80.5445, floor=1, building=None)
        b2_loc = self.store.list_locations(building="B2")[0]
        added_path = self.store.add_path(loc_out["id"], b2_loc["id"], "OUTSIDE")
        del_res = self.store.delete_location(loc_out["id"], cascade_paths=True)
        self.assertIn(added_path["id"], del_res["deleted_path_ids"])

    def test_mcp_protocol_and_tools(self) -> None:
        init_resp = self.mcp.handle_message(
            {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}}
        )
        self.assertEqual(init_resp["result"]["serverInfo"]["name"], "watmap-studio")

        tools_resp = self.mcp.handle_message(
            {"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}}
        )
        tool_names = {t["name"] for t in tools_resp["result"]["tools"]}
        self.assertIn("find_route", tool_names)
        self.assertIn("find_route_locations", tool_names)
        self.assertIn("upsert_floor_plan", tool_names)
        self.assertIn("pixel_to_latlng", tool_names)
        self.assertIn("inspect_building_connections", tool_names)
        self.assertIn("bulk_upsert_indoor_graph", tool_names)
        self.assertIn("split_path", tool_names)
        self.assertIn("delete_building", tool_names)
        self.assertIn("preview_in_studio", tool_names)

        route_resp = self.mcp.handle_message(
            {
                "jsonrpc": "2.0",
                "id": 3,
                "method": "tools/call",
                "params": {
                    "name": "find_route",
                    "arguments": {"start_building": "MC", "end_building": "DC"},
                },
            }
        )
        self.assertFalse(route_resp["result"]["isError"])
        self.assertTrue(any(ev[0] == "preview_route" for ev in self.events))

        res_read = self.mcp.handle_message(
            {
                "jsonrpc": "2.0",
                "id": 4,
                "method": "resources/read",
                "params": {"uri": "watmap://summary"},
            }
        )
        summary = json.loads(res_read["result"]["contents"][0]["text"])
        self.assertEqual(summary["buildings_count"], 64)

        del_resp = self.mcp.handle_message(
            {
                "jsonrpc": "2.0",
                "id": 5,
                "method": "tools/call",
                "params": {
                    "name": "delete_building",
                    "arguments": {"building": "SLC", "cascade": True},
                },
            }
        )
        self.assertFalse(del_resp["result"]["isError"])
        self.assertEqual(self.store.get_summary()["buildings_count"], 63)

    def test_http_server_and_mcp_endpoint(self) -> None:
        server, stop_event = create_server("127.0.0.1", 0, self.tmp_dir)
        port = server.server_address[1]
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=3) as r:
                self.assertEqual(r.status, 200)
                html = r.read().decode("utf-8")
                self.assertIn("WatMap Studio", html)

            with urllib.request.urlopen(
                f"http://127.0.0.1:{port}/api/route?start=QNC&end=B1&weather=snowy",
                timeout=3,
            ) as r:
                route = json.loads(r.read().decode("utf-8"))
                self.assertTrue(route["found"])

            req = urllib.request.Request(
                f"http://127.0.0.1:{port}/mcp",
                data=json.dumps(
                    {
                        "jsonrpc": "2.0",
                        "id": 99,
                        "method": "tools/call",
                        "params": {"name": "get_map_summary", "arguments": {}},
                    }
                ).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=3) as r:
                mcp_res = json.loads(r.read().decode("utf-8"))
                summary = json.loads(mcp_res["result"]["content"][0]["text"])
                self.assertGreaterEqual(summary["paths_count"], 1365)

            # Streamable HTTP MCP: GET with Accept: text/event-stream -> 405; DELETE -> 204
            sse_req = urllib.request.Request(
                f"http://127.0.0.1:{port}/mcp",
                headers={"Accept": "text/event-stream"},
                method="GET",
            )
            with self.assertRaises(urllib.error.HTTPError) as ctx:
                urllib.request.urlopen(sse_req, timeout=3)
            self.assertEqual(ctx.exception.code, 405)

            del_req = urllib.request.Request(
                f"http://127.0.0.1:{port}/mcp",
                method="DELETE",
            )
            with urllib.request.urlopen(del_req, timeout=3) as r:
                self.assertEqual(r.status, 204)

            # Validate .agents/plugins/watmap-studio manifests
            plugin_dir = REPO_DATA_DIR.parents[1] / ".agents" / "plugins" / "watmap-studio"
            plugin_meta = json.loads((plugin_dir / "plugin.json").read_text(encoding="utf-8"))
            mcp_cfg = json.loads((plugin_dir / "mcp_config.json").read_text(encoding="utf-8"))
            self.assertEqual(plugin_meta["name"], "watmap-studio")
            self.assertEqual(
                mcp_cfg["mcpServers"]["watmap-studio"]["url"],
                "http://127.0.0.1:8765/mcp",
            )
        finally:
            stop_event.set()
            server.shutdown()
            server.server_close()

    def test_floor_plan_pixel_conversion_and_bulk_indoor_graph(self) -> None:
        fp = self.store.upsert_floor_plan(
            building="MC",
            floor=2,
            floor_label="2F",
            image_asset="assets/floorplans/MC/2.webp",
            image_width=1000,
            image_height=500,
            top_left=[43.4723, -80.5442],
            bottom_left=[43.4720, -80.5442],
            bottom_right=[43.4720, -80.5436],
        )
        self.assertEqual(fp["id"], "MC-F2")
        pts = self.store.convert_pixel_to_latlng("MC", 2, [[0, 0], [1000, 500]])
        self.assertAlmostEqual(pts[0][0], 43.4723, places=6)
        self.assertAlmostEqual(pts[0][1], -80.5442, places=6)
        self.assertAlmostEqual(pts[1][0], 43.4720, places=6)
        self.assertAlmostEqual(pts[1][1], -80.5436, places=6)

        mc_conn = self.store.inspect_building_connections("MC")
        self.assertGreater(len(mc_conn["external_paths"]), 0)
        mc_hub = next(l for l in mc_conn["locations"] if l["floor"] == 2)

        bulk = self.store.bulk_upsert_indoor_graph(
            building="MC",
            locations=[
                {"name": "MC-F2-CTEST1", "floor": 2, "kind": "corridor", "px": 100, "py": 250},
                {"name": "MC-F2-CTEST2", "floor": 2, "kind": "corridor", "px": 900, "py": 250},
                {"name": "MC-F2-RTEST999", "floor": 2, "kind": "room", "room_code": "TEST999", "px": 500, "py": 150},
            ],
            paths=[
                {"loc_a": mc_hub["name"], "loc_b": "MC-F2-CTEST1", "path_type": "INSIDE"},
                {"loc_a": "MC-F2-CTEST1", "loc_b": "MC-F2-CTEST2", "path_type": "INSIDE"},
            ],
            auto_snap_rooms=True,
        )
        self.assertGreaterEqual(bulk["snapped_rooms_count"], 1)
        room = next(l for l in self.store.locations if l["name"] == "MC-F2-RTEST999")
        route = self.store.find_route_locations(mc_hub["id"], room["id"], weather="snowy")
        self.assertTrue(route["found"])
        self.assertGreater(route["total_meters"], 0)


if __name__ == "__main__":
    unittest.main()
