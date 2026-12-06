#!/usr/bin/env python3
"""Command-line bridge to WatMap Studio's MapStudioStore (no MCP client needed).

Every command loads the store fresh from ``assets/data`` and writes atomically,
so it is safe to call from many short-lived processes. Mutations are only ever
performed through ``apply-spec`` / ``upsert-floor`` / ``dedupe``: serialize those
(one at a time) so two writers never interleave.

Examples:
    python scripts/studio_cli.py summary
    python scripts/studio_cli.py inspect AL
    python scripts/studio_cli.py diagnostics --building AL
    python scripts/studio_cli.py pixel AL 1 120,340 900,1200
    python scripts/studio_cli.py apply-spec specs/AL.json
    python scripts/studio_cli.py upsert-floor AL --georef raw_floorplans/AL/_work/georef.json
    python scripts/studio_cli.py route-locations "AL-F1-R105" "MC-F2"
"""

from __future__ import annotations

import argparse
import contextlib
import json
import os
import sys
import time
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))

from tools.map_studio.store import MapStudioStore  # noqa: E402

LOCK_PATH = REPO_ROOT / "raw_floorplans" / ".studio.lock"


@contextlib.contextmanager
def exclusive(timeout_s: float = 900.0):
    """Cross-process exclusive lock so concurrent agents never interleave writes.

    MapStudioStore loads at construction and rewrites whole JSON files on save;
    two live stores can lose each other's edits. Every mutating command holds
    this lock across its entire read-modify-write.
    """
    LOCK_PATH.parent.mkdir(parents=True, exist_ok=True)
    deadline = time.time() + timeout_s
    fh = open(LOCK_PATH, "a+")
    try:
        while True:
            try:
                if os.name == "nt":
                    import msvcrt

                    fh.seek(0)
                    msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl

                    fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except OSError:
                if time.time() > deadline:
                    raise SystemExit("Timed out waiting for the WatMap Studio lock.")
                time.sleep(0.25)
        yield
    finally:
        try:
            if os.name == "nt":
                import msvcrt

                fh.seek(0)
                msvcrt.locking(fh.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl

                fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
        except OSError:
            pass
        fh.close()


DATA_DIR: Path | None = None


def _store() -> MapStudioStore:
    return MapStudioStore(data_dir=DATA_DIR)


def _print(obj: Any) -> None:
    print(json.dumps(obj, indent=2, ensure_ascii=False))


def _building_id_of(store: MapStudioStore, name: str) -> str | None:
    b = store._resolve_building(name)
    return b["id"] if b else None


def filter_issues(issues: list[dict[str, Any]], store: MapStudioStore, building: str | None) -> list[dict[str, Any]]:
    if not building:
        return issues
    bid = _building_id_of(store, building)
    prefix = building.upper() + "-"
    _, loc_by_id, _ = store._indexes()
    out = []
    for issue in issues:
        if issue["entity_type"] == "building" and issue["entity_id"] == bid:
            out.append(issue)
            continue
        loc = loc_by_id.get(issue["entity_id"])
        if loc and loc.get("building_id") == bid:
            out.append(issue)
            continue
        detail = issue.get("detail") or ""
        title = issue.get("title") or ""
        if prefix in title or prefix in detail:
            out.append(issue)
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description="WatMap Studio CLI")
    sub = ap.add_subparsers(dest="cmd", required=True)

    sub.add_parser("summary")
    p = sub.add_parser("buildings")
    p.add_argument("query", nargs="?", default=None)

    p = sub.add_parser("inspect")
    p.add_argument("building")

    p = sub.add_parser("locations")
    p.add_argument("building")
    p.add_argument("--floor", type=int, default=None)

    p = sub.add_parser("paths")
    p.add_argument("--building", default=None)
    p.add_argument("--type", default=None)
    p.add_argument("--limit", type=int, default=500)

    p = sub.add_parser("diagnostics")
    p.add_argument("--building", default=None)
    p.add_argument("--code", default=None)
    p.add_argument("--severity", default=None)
    p.add_argument("--limit", type=int, default=500)

    p = sub.add_parser("floorplans")
    p.add_argument("--building", default=None)

    p = sub.add_parser("pixel")
    p.add_argument("building")
    p.add_argument("floor", type=int)
    p.add_argument("points", nargs="+")

    p = sub.add_parser("unpixel")
    p.add_argument("building")
    p.add_argument("floor", type=int)
    p.add_argument("latlngs", nargs="*", help="lat,lng pairs")
    p.add_argument("--nodes", action="store_true", help="Convert every location of this building on this floor instead.")

    p = sub.add_parser("apply-spec")
    p.add_argument("spec")
    p.add_argument("--dry-run", action="store_true")

    p = sub.add_parser("upsert-floor")
    p.add_argument("building")
    p.add_argument("--georef", required=True)

    p = sub.add_parser("route-locations")
    p.add_argument("start")
    p.add_argument("end")
    p.add_argument("--weather", default="snowy")

    p = sub.add_parser("route-buildings")
    p.add_argument("start")
    p.add_argument("end")
    p.add_argument("--weather", default="snowy")

    p = sub.add_parser("dedupe")
    p.add_argument("--type", default="STAIRS")
    p.add_argument("--apply", action="store_true")

    ap.add_argument("--data-dir", default=None, help="Override assets/data (used for isolated trial runs).")
    args = ap.parse_args()
    global DATA_DIR
    if args.data_dir:
        DATA_DIR = Path(args.data_dir).resolve()
    store = _store()

    if args.cmd == "summary":
        _print(store.get_summary())
        return

    if args.cmd == "buildings":
        _print(store.list_buildings(query=args.query))
        return

    if args.cmd == "inspect":
        _print(store.inspect_building_connections(args.building))
        return

    if args.cmd == "locations":
        _print(store.list_locations(building=args.building, floor=args.floor))
        return

    if args.cmd == "paths":
        _print(
            store.list_paths(
                path_type=args.type, building=args.building, limit=args.limit
            )
        )
        return

    if args.cmd == "diagnostics":
        res = store.run_diagnostics(severity=args.severity, code=args.code, limit=100000)
        issues = filter_issues(res["issues"], store, args.building)
        _print(
            {
                "total_all": res["total"],
                "total_filtered": len(issues),
                "severity_counts": {
                    s: sum(1 for i in issues if i["severity"] == s)
                    for s in ("error", "warning", "info")
                },
                "code_counts": {
                    c: sum(1 for i in issues if i["code"] == c)
                    for c in sorted({i["code"] for i in issues})
                },
                "issues": issues[: args.limit],
            }
        )
        return

    if args.cmd == "floorplans":
        _print(store.list_floor_plans(building=args.building))
        return

    if args.cmd == "pixel":
        pts = [[float(v) for v in p.split(",")] for p in args.points]
        conv = store.convert_pixel_to_latlng(args.building, args.floor, pts)
        _print(
            [
                {"px": pts[i], "latlng": conv[i]}
                for i in range(len(pts))
            ]
        )
        return

    if args.cmd == "unpixel":
        plans = store.list_floor_plans(building=args.building)
        plan = next((p for p in plans if int(p["floor"]) == args.floor), None)
        if plan is None:
            raise SystemExit(f"No floor plan for {args.building} floor {args.floor}")
        tl = plan["corners"]["top_left"]
        bl = plan["corners"]["bottom_left"]
        br = plan["corners"]["bottom_right"]
        w = float(plan["image_width"])
        h = float(plan["image_height"])
        a11, a12 = br[0] - bl[0], bl[0] - tl[0]
        a21, a22 = br[1] - bl[1], bl[1] - tl[1]

        def to_px(lat: float, lng: float) -> list[float]:
            det = a11 * a22 - a12 * a21
            b1, b2 = lat - tl[0], lng - tl[1]
            s = (b1 * a22 - a12 * b2) / det
            t = (a11 * b2 - b1 * a21) / det
            return [round(s * w, 1), round(t * h, 1)]

        if args.nodes:
            out = []
            for loc in store.locations:
                if loc.get("building_id") != plan["building_id"] or int(loc.get("floor", -99)) != args.floor:
                    continue
                px = to_px(loc["lat"], loc["lng"])
                out.append({"name": loc["name"], "px": px[0], "py": px[1]})
            _print(out)
            return
        pairs = [[float(v) for v in s.split(",")] for s in args.latlngs]
        _print([{"latlng": p, "px": to_px(p[0], p[1])} for p in pairs])
        return

    if args.cmd == "apply-spec":
        spec_path = Path(args.spec)
        spec = json.loads(spec_path.read_text(encoding="utf-8"))
        if not args.dry_run:
            with exclusive():
                store = _store()
                res = store.bulk_upsert_indoor_graph(
                    building=spec["building"],
                    locations=spec.get("nodes"),
                    paths=spec.get("edges"),
                    remove_location_ids=spec.get("remove_location_ids"),
                    remove_path_ids=spec.get("remove_path_ids"),
                    auto_snap_rooms=bool(spec.get("auto_snap_rooms", True)),
                )
            _print(
                {
                    "building": res["building"],
                    "created_locations": res["created_locations_count"],
                    "updated_locations": res["updated_locations_count"],
                    "created_paths": res["created_paths_count"],
                    "snapped_rooms": res["snapped_rooms_count"],
                    "removed_locations": res["removed_locations_count"],
                    "removed_paths": res["removed_paths_count"],
                }
            )
            return
        b = _store()._resolve_building(spec["building"])
        existing = {l["name"] for l in _store().locations if l.get("building_id") == b["id"]}
        new_nodes = [n["name"] for n in spec.get("nodes", []) if n["name"] not in existing]
        _print(
            {
                "building": b["name"],
                "nodes_in_spec": len(spec.get("nodes", [])),
                "nodes_new": len(new_nodes),
                "edges_in_spec": len(spec.get("edges", [])),
                "remove_path_ids": spec.get("remove_path_ids", []),
                "remove_location_ids": spec.get("remove_location_ids", []),
            }
        )
        return

    if args.cmd == "upsert-floor":
        georef = json.loads(Path(args.georef).read_text(encoding="utf-8"))
        applied = 0
        with exclusive():
            store = _store()
            for _, rec in sorted(georef.items(), key=lambda kv: int(kv[0])):
                store.upsert_floor_plan(
                    building=args.building,
                    floor=int(rec["floor"]),
                    floor_label=rec["floor_label"],
                    image_asset=rec["image_asset"],
                    image_width=int(rec["image_width"]),
                    image_height=int(rec["image_height"]),
                    top_left=rec["top_left"],
                    bottom_left=rec["bottom_left"],
                    bottom_right=rec["bottom_right"],
                )
                applied += 1
        _print({"building": args.building.upper(), "floor_plans_written": applied})
        return

    if args.cmd == "route-locations":
        def resolve(ref: str) -> str:
            """Accept a node id, a location name, or <BLDG>-F<n>[-R]<code>."""
            key = ref.strip()
            by_id = {l["id"]: l for l in store.locations}
            if key in by_id:
                return key
            lower = key.lower()
            for l in store.locations:
                if l["name"].lower() == lower:
                    return l["id"]
            raise SystemExit(f"Unknown location: {ref!r}")
        _print(store.find_route_locations(resolve(args.start), resolve(args.end), weather=args.weather))
        return

    if args.cmd == "route-buildings":
        _print(store.find_route(args.start, args.end, weather=args.weather))
        return

    if args.cmd == "dedupe":
        _print(
            store.deduplicate_paths(path_type=args.type, dry_run=not args.apply)
        )
        return

    raise SystemExit(f"unknown command {args.cmd}")


if __name__ == "__main__":
    main()