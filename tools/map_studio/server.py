#!/usr/bin/env python3
"""WatMap Studio HTTP server, SSE live-sync hub, and Streamable HTTP MCP endpoint.

Usage:
    python tools/map_studio/server.py --port 8765
"""

from __future__ import annotations

import argparse
import json
import mimetypes
import queue
import sys
import threading
import time
import urllib.parse
from collections import deque
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    from tools.map_studio.mcp_core import MCPDispatcher
    from tools.map_studio.store import MapStudioStore
else:
    from .mcp_core import MCPDispatcher
    from .store import MapStudioStore

STATIC_DIR = (Path(__file__).resolve().parent / "static").resolve()
FLOORPLANS_DIR = (Path(__file__).resolve().parents[2] / "assets" / "floorplans").resolve()


class EventBus:
    """Thread-safe SSE broadcast hub with recent activity feed & last preview state."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._clients: set[queue.Queue[dict[str, Any]]] = set()
        self._activity: deque[dict[str, Any]] = deque(maxlen=60)
        self._last_preview: dict[str, Any] | None = None

    def subscribe(self) -> queue.Queue[dict[str, Any]]:
        q: queue.Queue[dict[str, Any]] = queue.Queue(maxsize=100)
        with self._lock:
            self._clients.add(q)
        return q

    def unsubscribe(self, q: queue.Queue[dict[str, Any]]) -> None:
        with self._lock:
            self._clients.discard(q)

    def publish(self, event_type: str, payload: dict[str, Any], revision: int) -> None:
        entry = {
            "type": event_type,
            "timestamp": time.strftime("%H:%M:%S"),
            "revision": revision,
            **payload,
        }
        with self._lock:
            self._activity.appendleft(entry)
            if event_type in ("preview_route", "focus_entity"):
                self._last_preview = entry
            clients = list(self._clients)
        for q in clients:
            try:
                q.put_nowait(entry)
            except queue.Full:
                try:
                    q.get_nowait()
                    q.put_nowait(entry)
                except Exception:
                    pass

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            return {
                "activity": list(self._activity),
                "last_preview": self._last_preview,
                "sse_clients": len(self._clients),
            }


class WatMapHTTPServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(
        self,
        server_address: tuple[str, int],
        store: MapStudioStore,
        bus: EventBus,
    ) -> None:
        self.store = store
        self.bus = bus
        self.mcp = MCPDispatcher(
            store,
            on_event=lambda et, pl: bus.publish(et, pl, store.revision),
        )
        super().__init__(server_address, WatMapRequestHandler)


class WatMapRequestHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server: WatMapHTTPServer

    def log_message(self, format: str, *args: Any) -> None:
        # Suppress noisy per-request logs except errors; keep stderr tidy
        pass

    def _read_json_body(self) -> Any:
        length = int(self.headers.get("Content-Length", "0") or "0")
        raw = self.rfile.read(length) if length > 0 else b"{}"
        return json.loads(raw.decode("utf-8"))

    def _send_json(self, status: int, data: Any) -> None:
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        try:
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers()
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def _send_error_json(self, status: int, message: str) -> None:
        self._send_json(status, {"error": message})

    def _serve_static(self, rel_path: str) -> None:
        clean = rel_path.lstrip("/") or "index.html"
        target = (STATIC_DIR / clean).resolve()
        if not str(target).startswith(str(STATIC_DIR)) or not target.is_file():
            self._send_error_json(HTTPStatus.NOT_FOUND, f"Static file not found: {clean}")
            return
        mime, _ = mimetypes.guess_type(str(target))
        if target.suffix == ".js":
            mime = "application/javascript; charset=utf-8"
        elif target.suffix == ".css":
            mime = "text/css; charset=utf-8"
        elif target.suffix == ".html":
            mime = "text/html; charset=utf-8"
        data = target.read_bytes()
        try:
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", mime or "application/octet-stream")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-cache")
            self.end_headers()
            self.wfile.write(data)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def _serve_sse(self) -> None:
        q = self.server.bus.subscribe()
        try:
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Connection", "keep-alive")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers()

            hello = {
                "type": "connected",
                "revision": self.server.store.revision,
                "timestamp": time.strftime("%H:%M:%S"),
            }
            self.wfile.write(f"data: {json.dumps(hello)}\n\n".encode("utf-8"))
            self.wfile.flush()

            while True:
                try:
                    event = q.get(timeout=15.0)
                    msg = f"data: {json.dumps(event, ensure_ascii=False)}\n\n".encode("utf-8")
                    self.wfile.write(msg)
                    self.wfile.flush()
                except queue.Empty:
                    self.wfile.write(b": ping\n\n")
                    self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError, OSError):
            pass
        finally:
            self.server.bus.unsubscribe(q)

    def do_OPTIONS(self) -> None:
        self.send_response(HTTPStatus.NO_CONTENT)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, PATCH, DELETE, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, Accept, Mcp-Session-Id")
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_GET(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        qs = urllib.parse.parse_qs(parsed.query)

        if path == "/" or path == "/index.html":
            self._serve_static("index.html")
            return
        if path.startswith("/static/"):
            self._serve_static(path[len("/static/") :])
            return
        if path.startswith("/assets/floorplans/"):
            rel = urllib.parse.unquote(path[len("/assets/floorplans/") :]).lstrip("/")
            target = (FLOORPLANS_DIR / rel).resolve()
            if not str(target).startswith(str(FLOORPLANS_DIR)) or not target.is_file():
                self._send_error_json(HTTPStatus.NOT_FOUND, f"Floorplan not found: {rel}")
                return
            mime, _ = mimetypes.guess_type(str(target))
            if target.suffix.lower() == ".webp":
                mime = "image/webp"
            data = target.read_bytes()
            try:
                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", mime or "application/octet-stream")
                self.send_header("Content-Length", str(len(data)))
                self.send_header("Cache-Control", "no-cache")
                self.end_headers()
                self.wfile.write(data)
            except (BrokenPipeError, ConnectionResetError):
                pass
            return
        if path == "/api/events":
            self._serve_sse()
            return
        if path == "/api/state":
            self.server.store.reload_if_changed()
            payload = self.server.store.get_state_payload()
            payload["studio"] = self.server.bus.snapshot()
            self._send_json(HTTPStatus.OK, payload)
            return
        if path == "/api/diagnostics":
            self.server.store.reload_if_changed()
            sev = qs.get("severity", [None])[0]
            code = qs.get("code", [None])[0]
            self._send_json(
                HTTPStatus.OK, self.server.store.run_diagnostics(severity=sev, code=code)
            )
            return
        if path == "/api/route":
            self.server.store.reload_if_changed()
            start = qs.get("start", [""])[0]
            end = qs.get("end", [""])[0]
            weather = qs.get("weather", ["snowy"])[0]
            try:
                res = self.server.store.find_route(start, end, weather=weather)
                self._send_json(HTTPStatus.OK, res)
            except Exception as exc:
                self._send_error_json(HTTPStatus.BAD_REQUEST, str(exc))
            return
        if path == "/api/route-points":
            self.server.store.reload_if_changed()
            try:
                slat = float(qs["slat"][0])
                slng = float(qs["slng"][0])
                elat = float(qs["elat"][0])
                elng = float(qs["elng"][0])
                weather = qs.get("weather", ["snowy"])[0]
                res = self.server.store.find_route_points(slat, slng, elat, elng, weather=weather)
                self._send_json(HTTPStatus.OK, res)
            except Exception as exc:
                self._send_error_json(HTTPStatus.BAD_REQUEST, str(exc))
            return
        if path == "/api/route-locations":
            self.server.store.reload_if_changed()
            try:
                sid = qs.get("start_id", [""])[0]
                eid = qs.get("end_id", [""])[0]
                weather = qs.get("weather", ["snowy"])[0]
                res = self.server.store.find_route_locations(sid, eid, weather=weather)
                self._send_json(HTTPStatus.OK, res)
            except Exception as exc:
                self._send_error_json(HTTPStatus.BAD_REQUEST, str(exc))
            return
        if path == "/api/floor-plans":
            self.server.store.reload_if_changed()
            b_q = qs.get("building", [None])[0]
            try:
                self._send_json(HTTPStatus.OK, self.server.store.list_floor_plans(building=b_q))
            except Exception as exc:
                self._send_error_json(HTTPStatus.BAD_REQUEST, str(exc))
            return
        if path.startswith("/api/building-connections/"):
            self.server.store.reload_if_changed()
            b_ref = urllib.parse.unquote(path[len("/api/building-connections/") :])
            try:
                self._send_json(HTTPStatus.OK, self.server.store.inspect_building_connections(b_ref))
            except Exception as exc:
                self._send_error_json(HTTPStatus.BAD_REQUEST, str(exc))
            return
        if path == "/mcp":
            accept = self.headers.get("Accept", "")
            if "text/event-stream" in accept.lower():
                self.send_response(HTTPStatus.METHOD_NOT_ALLOWED)
                self.send_header("Allow", "POST, DELETE")
                self.send_header("Access-Control-Allow-Origin", "*")
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            self._send_json(
                HTTPStatus.OK,
                {
                    "name": "watmap-studio",
                    "transport": "streamable-http",
                    "endpoint": "/mcp",
                    "hint": "POST JSON-RPC 2.0 MCP requests to /mcp",
                },
            )
            return

        self._send_error_json(HTTPStatus.NOT_FOUND, f"Unknown route: {path}")

    def do_POST(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path

        try:
            body = self._read_json_body()
        except Exception as exc:
            self._send_error_json(HTTPStatus.BAD_REQUEST, f"Invalid JSON: {exc}")
            return

        try:
            if path == "/mcp":
                if isinstance(body, list):
                    responses = [
                        r
                        for r in (self.server.mcp.handle_message(item) for item in body)
                        if r is not None
                    ]
                    self._send_json(HTTPStatus.OK, responses)
                    return
                resp = self.server.mcp.handle_message(body)
                if resp is None:
                    self.send_response(HTTPStatus.ACCEPTED)
                    self.send_header("Access-Control-Allow-Origin", "*")
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                self._send_json(HTTPStatus.OK, resp)
                return

            if path == "/api/locations":
                loc = self.server.store.add_location(
                    name=body["name"],
                    lat=body["lat"],
                    lng=body["lng"],
                    floor=body.get("floor", 1),
                    building=body.get("building"),
                    location_id=body.get("id"),
                    kind=body.get("kind"),
                    room_code=body.get("room_code"),
                )
                self.server.bus.publish(
                    "graph_changed",
                    {
                        "source": "ui",
                        "action": "add_location",
                        "entity_type": "location",
                        "entity_id": loc["id"],
                        "focus_latlng": [loc["lat"], loc["lng"]],
                        "message": f"Added location {loc['name']}",
                    },
                    self.server.store.revision,
                )
                self._send_json(HTTPStatus.CREATED, loc)
                return

            if path == "/api/paths":
                created = self.server.store.add_path(
                    loc_a_id=body["loc_a_id"],
                    loc_b_id=body["loc_b_id"],
                    path_type=body["path_type"],
                    waypoints=body.get("waypoints"),
                    building=body.get("building"),
                    path_id=body.get("id"),
                )
                self.server.bus.publish(
                    "graph_changed",
                    {
                        "source": "ui",
                        "action": "add_path",
                        "entity_type": "path",
                        "entity_id": created["id"],
                        "message": f"Added {created['path_type']} path {created['loc_a']['name']} ↔ {created['loc_b']['name']}",
                    },
                    self.server.store.revision,
                )
                self._send_json(HTTPStatus.CREATED, created)
                return

            if path.startswith("/api/paths/") and path.endswith("/split"):
                pid = urllib.parse.unquote(path[len("/api/paths/") : -len("/split")])
                res = self.server.store.split_path(
                    path_id=pid,
                    split_points=body["split_points"],
                    segment_types=body["segment_types"],
                    portal_names=body.get("portal_names"),
                    portal_buildings=body.get("portal_buildings"),
                    portal_floors=body.get("portal_floors"),
                )
                self.server.bus.publish(
                    "graph_changed",
                    {
                        "source": "ui",
                        "action": "split_path",
                        "entity_type": "path",
                        "entity_id": res["created_paths"][0]["id"] if res["created_paths"] else None,
                        "message": f"Split path into {' → '.join(body['segment_types'])}",
                    },
                    self.server.store.revision,
                )
                self._send_json(HTTPStatus.OK, res)
                return

            if path == "/api/deduplicate":
                res = self.server.store.deduplicate_paths(
                    path_type=body.get("path_type", "STAIRS"),
                    dry_run=bool(body.get("dry_run", False)),
                )
                if not res["dry_run"] and res["duplicate_count"] > 0:
                    self.server.bus.publish(
                        "graph_changed",
                        {
                            "source": "ui",
                            "action": "deduplicate",
                            "message": f"Removed {res['duplicate_count']} duplicate paths",
                        },
                        self.server.store.revision,
                    )
                self._send_json(HTTPStatus.OK, res)
                return

            if path == "/api/undo":
                res = self.server.store.undo()
                self.server.bus.publish(
                    "graph_changed",
                    {
                        "source": "ui",
                        "action": "undo",
                        "message": "Undid last change",
                    },
                    self.server.store.revision,
                )
                self._send_json(HTTPStatus.OK, res)
                return

            if path == "/api/floor-plans":
                fp = self.server.store.upsert_floor_plan(
                    building=body["building"],
                    floor=body["floor"],
                    floor_label=body.get("floor_label", f"{body['floor']}F"),
                    image_asset=body["image_asset"],
                    image_width=body["image_width"],
                    image_height=body["image_height"],
                    top_left=body["top_left"],
                    bottom_left=body["bottom_left"],
                    bottom_right=body["bottom_right"],
                    plan_id=body.get("id"),
                )
                self.server.bus.publish(
                    "graph_changed",
                    {
                        "source": "ui",
                        "action": "upsert_floor_plan",
                        "entity_type": "floor_plan",
                        "entity_id": fp["id"],
                        "focus_latlng": [
                            (fp["bounds"]["north"] + fp["bounds"]["south"]) / 2.0,
                            (fp["bounds"]["east"] + fp["bounds"]["west"]) / 2.0,
                        ],
                        "message": f"Updated floor plan {fp['id']}",
                    },
                    self.server.store.revision,
                )
                self._send_json(HTTPStatus.OK, fp)
                return

            if path == "/api/indoor-graph":
                res = self.server.store.bulk_upsert_indoor_graph(
                    building=body["building"],
                    locations=body.get("locations"),
                    paths=body.get("paths"),
                    remove_location_ids=body.get("remove_location_ids"),
                    remove_path_ids=body.get("remove_path_ids"),
                    auto_snap_rooms=bool(body.get("auto_snap_rooms", True)),
                )
                self.server.bus.publish(
                    "graph_changed",
                    {
                        "source": "ui",
                        "action": "bulk_upsert_indoor_graph",
                        "message": f"Updated indoor graph for {res['building']}",
                    },
                    self.server.store.revision,
                )
                self._send_json(HTTPStatus.OK, res)
                return

            if path == "/api/ui-event":
                ev_type = body.get("type", "graph_changed")
                payload = body.get("payload") or {}
                if ev_type == "graph_changed":
                    self.server.store.reload_if_changed()
                self.server.bus.publish(ev_type, payload, self.server.store.revision)
                self._send_json(HTTPStatus.OK, {"ok": True})
                return

            self._send_error_json(HTTPStatus.NOT_FOUND, f"Unknown endpoint: {path}")
        except Exception as exc:
            self._send_error_json(HTTPStatus.BAD_REQUEST, str(exc))

    def do_PATCH(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path

        try:
            body = self._read_json_body()
        except Exception as exc:
            self._send_error_json(HTTPStatus.BAD_REQUEST, f"Invalid JSON: {exc}")
            return

        try:
            if path.startswith("/api/locations/"):
                lid = urllib.parse.unquote(path[len("/api/locations/") :])
                kwargs = {
                    k: body[k]
                    for k in ("name", "lat", "lng", "floor", "building", "kind", "room_code")
                    if k in body
                }
                updated = self.server.store.update_location(lid, **kwargs)
                self.server.bus.publish(
                    "graph_changed",
                    {
                        "source": "ui",
                        "action": "update_location",
                        "entity_type": "location",
                        "entity_id": lid,
                        "focus_latlng": [updated["lat"], updated["lng"]],
                        "message": f"Updated location {updated['name']}",
                    },
                    self.server.store.revision,
                )
                self._send_json(HTTPStatus.OK, updated)
                return

            if path.startswith("/api/floor-plans/"):
                fpid = urllib.parse.unquote(path[len("/api/floor-plans/") :])
                res = self.server.store.delete_floor_plan(fpid)
                self.server.bus.publish(
                    "graph_changed",
                    {
                        "source": "ui",
                        "action": "delete_floor_plan",
                        "entity_type": "floor_plan",
                        "entity_id": fpid,
                        "message": f"Deleted floor plan {fpid}",
                    },
                    self.server.store.revision,
                )
                self._send_json(HTTPStatus.OK, res)
                return

            if path.startswith("/api/paths/"):
                pid = urllib.parse.unquote(path[len("/api/paths/") :])
                kwargs = {
                    k: body[k]
                    for k in ("path_type", "waypoints", "loc_a_id", "loc_b_id", "building")
                    if k in body
                }
                updated = self.server.store.update_path(pid, **kwargs)
                self.server.bus.publish(
                    "graph_changed",
                    {
                        "source": "ui",
                        "action": "update_path",
                        "entity_type": "path",
                        "entity_id": pid,
                        "message": f"Updated path {updated['loc_a']['name']} ↔ {updated['loc_b']['name']}",
                    },
                    self.server.store.revision,
                )
                self._send_json(HTTPStatus.OK, updated)
                return

            self._send_error_json(HTTPStatus.NOT_FOUND, f"Unknown endpoint: {path}")
        except Exception as exc:
            self._send_error_json(HTTPStatus.BAD_REQUEST, str(exc))

    def do_DELETE(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        qs = urllib.parse.parse_qs(parsed.query)

        try:
            if path == "/mcp":
                self.send_response(HTTPStatus.NO_CONTENT)
                self.send_header("Access-Control-Allow-Origin", "*")
                self.send_header("Content-Length", "0")
                self.end_headers()
                return

            if path.startswith("/api/buildings/"):
                bid = urllib.parse.unquote(path[len("/api/buildings/") :])
                cascade = qs.get("cascade", ["true"])[0].lower() in ("1", "true", "yes")
                res = self.server.store.delete_building(bid, cascade=cascade)
                self.server.bus.publish(
                    "graph_changed",
                    {
                        "source": "ui",
                        "action": "delete_building",
                        "entity_type": "building",
                        "entity_id": res["deleted_building"]["id"],
                        "message": f"Deleted building {res['deleted_building']['name']}",
                    },
                    self.server.store.revision,
                )
                self._send_json(HTTPStatus.OK, res)
                return

            if path.startswith("/api/locations/"):
                lid = urllib.parse.unquote(path[len("/api/locations/") :])
                cascade = qs.get("cascade", ["false"])[0].lower() in ("1", "true", "yes")
                res = self.server.store.delete_location(lid, cascade_paths=cascade)
                self.server.bus.publish(
                    "graph_changed",
                    {
                        "source": "ui",
                        "action": "delete_location",
                        "entity_type": "location",
                        "entity_id": lid,
                        "message": f"Deleted location {res['deleted_location']['name']}",
                    },
                    self.server.store.revision,
                )
                self._send_json(HTTPStatus.OK, res)
                return

            if path.startswith("/api/floor-plans/"):
                fpid = urllib.parse.unquote(path[len("/api/floor-plans/") :])
                res = self.server.store.delete_floor_plan(fpid)
                self.server.bus.publish(
                    "graph_changed",
                    {
                        "source": "ui",
                        "action": "delete_floor_plan",
                        "entity_type": "floor_plan",
                        "entity_id": fpid,
                        "message": f"Deleted floor plan {fpid}",
                    },
                    self.server.store.revision,
                )
                self._send_json(HTTPStatus.OK, res)
                return

            if path.startswith("/api/paths/"):
                pid = urllib.parse.unquote(path[len("/api/paths/") :])
                res = self.server.store.delete_path(pid)
                self.server.bus.publish(
                    "graph_changed",
                    {
                        "source": "ui",
                        "action": "delete_path",
                        "entity_type": "path",
                        "entity_id": pid,
                        "message": f"Deleted path {pid[:8]}",
                    },
                    self.server.store.revision,
                )
                self._send_json(HTTPStatus.OK, res)
                return

            self._send_error_json(HTTPStatus.NOT_FOUND, f"Unknown endpoint: {path}")
        except Exception as exc:
            self._send_error_json(HTTPStatus.BAD_REQUEST, str(exc))


def _start_file_watcher(server: WatMapHTTPServer, stop_event: threading.Event) -> threading.Thread:
    def _watch() -> None:
        while not stop_event.wait(0.35):
            try:
                if server.store.reload_if_changed():
                    server.bus.publish(
                        "graph_changed",
                        {
                            "source": "file_watch",
                            "action": "external_edit",
                            "message": "Detected file change in assets/data/*.json",
                        },
                        server.store.revision,
                    )
            except Exception:
                pass

    t = threading.Thread(target=_watch, daemon=True, name="watmap-file-watcher")
    t.start()
    return t


def create_server(
    host: str = "127.0.0.1",
    port: int = 8765,
    data_dir: str | Path | None = None,
) -> tuple[WatMapHTTPServer, threading.Event]:
    store = MapStudioStore(data_dir=data_dir)
    bus = EventBus()
    server = WatMapHTTPServer((host, port), store, bus)
    stop_event = threading.Event()
    _start_file_watcher(server, stop_event)
    return server, stop_event


def main() -> None:
    parser = argparse.ArgumentParser(description="WatMap Studio web + MCP server")
    parser.add_argument("--host", type=str, default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--data-dir", type=str, default=None)
    args = parser.parse_args()

    server, stop_event = create_server(args.host, args.port, args.data_dir)
    actual_port = server.server_address[1]
    print(f"WatMap Studio listening on http://{args.host}:{actual_port}")
    print(f"Streamable HTTP MCP endpoint: http://{args.host}:{actual_port}/mcp")
    print(f"Data directory: {server.store.data_dir}")
    sys.stdout.flush()

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        stop_event.set()
        server.server_close()


if __name__ == "__main__":
    main()
