"""Zero-dependency JSON-RPC 2.0 MCP dispatcher for WatMap Studio."""

from __future__ import annotations

import json
from typing import Any, Callable

from .store import MapStudioStore, PATH_TYPES, VERTICAL_PATH_TYPES

PROTOCOL_VERSION = "2025-03-26"

EventCallback = Callable[[str, dict[str, Any]], None]


def _tool_def(
    name: str, description: str, properties: dict[str, Any], required: list[str] | None = None
) -> dict[str, Any]:
    return {
        "name": name,
        "description": description,
        "inputSchema": {
            "type": "object",
            "properties": properties,
            **({"required": required} if required else {}),
        },
    }


TOOLS: list[dict[str, Any]] = [
    _tool_def(
        "get_map_summary",
        "Get counts of buildings, locations, paths, path types, data directory, and undo depth.",
        {},
    ),
    _tool_def(
        "list_buildings",
        "List WatMap buildings, optionally filtered by substring query on short or full name.",
        {"query": {"type": "string", "description": "Optional name search query (e.g. 'MC', 'Biology')."}},
    ),
    _tool_def(
        "list_locations",
        "List location nodes filtered by building name/ID, floor, null-building status, or name query.",
        {
            "building": {"type": "string", "description": "Building short name, full name, or ID."},
            "floor": {"type": "integer", "description": "Filter by floor number."},
            "only_null_building": {
                "type": "boolean",
                "description": "When true, return only locations with building_id == null.",
            },
            "query": {"type": "string", "description": "Substring filter on location name or ID."},
        },
    ),
    _tool_def(
        "list_paths",
        "List paths filtered by path_type, building, or connected location_id.",
        {
            "path_type": {"type": "string", "enum": list(PATH_TYPES)},
            "building": {"type": "string", "description": "Building name or ID."},
            "location_id": {"type": "string", "description": "Filter paths connected to this location ID."},
            "limit": {"type": "integer", "default": 200},
        },
    ),
    _tool_def(
        "get_path",
        "Get full details, endpoints, waypoints, and lengths for a single path by ID.",
        {"path_id": {"type": "string"}},
        required=["path_id"],
    ),
    _tool_def(
        "find_route",
        "Compute exact WatMap A* route between two buildings (snowy or sunny) with steps and route issues. By default updates the live Studio UI.",
        {
            "start_building": {"type": "string", "description": "Start building short name (e.g. 'QNC') or ID."},
            "end_building": {"type": "string", "description": "End building short name (e.g. 'B1') or ID."},
            "weather": {"type": "string", "enum": ["snowy", "sunny"], "default": "snowy"},
            "preview_in_ui": {
                "type": "boolean",
                "default": True,
                "description": "Push this route live to connected Map Studio browser tabs.",
            },
        },
        required=["start_building", "end_building"],
    ),
    _tool_def(
        "find_route_points",
        "Compute point-to-point A* route between two arbitrary [lat, lng] coordinates.",
        {
            "start_lat": {"type": "number"},
            "start_lng": {"type": "number"},
            "end_lat": {"type": "number"},
            "end_lng": {"type": "number"},
            "weather": {"type": "string", "enum": ["snowy", "sunny"], "default": "snowy"},
        },
        required=["start_lat", "start_lng", "end_lat", "end_lng"],
    ),
    _tool_def(
        "run_diagnostics",
        "Inspect the campus graph for modeling, routing, duplicate, and cartographic issues.",
        {
            "severity": {"type": "string", "enum": ["error", "warning", "info"]},
            "code": {"type": "string", "description": "Filter by diagnostic code (e.g. BRIDGE_OR_TUNNEL_FROM_HUB)."},
            "limit": {"type": "integer", "default": 200},
        },
    ),
    _tool_def(
        "add_location",
        "Create a new Location node (e.g. building edge portal or outdoor junction) and save to locations.json.",
        {
            "name": {"type": "string"},
            "lat": {"type": "number"},
            "lng": {"type": "number"},
            "floor": {"type": "integer", "default": 1},
            "building": {"type": ["string", "null"], "description": "Optional building name or ID (null for outdoor junction)."},
            "location_id": {"type": "string", "description": "Optional explicit UUID."},
            "kind": {"type": "string", "description": "Optional node role: hub, corridor, room, stairs, elevator, entrance, portal, washroom."},
            "room_code": {"type": "string", "description": "Optional room number/code (e.g. '168', '271')."},
        },
        required=["name", "lat", "lng"],
    ),
    _tool_def(
        "update_location",
        "Update an existing Location's name, coordinates, floor, building, kind, or room_code.",
        {
            "location_id": {"type": "string"},
            "name": {"type": "string"},
            "lat": {"type": "number"},
            "lng": {"type": "number"},
            "floor": {"type": "integer"},
            "building": {"type": ["string", "null"]},
            "kind": {"type": ["string", "null"]},
            "room_code": {"type": ["string", "null"]},
        },
        required=["location_id"],
    ),
    _tool_def(
        "delete_location",
        "Delete a Location node. Set cascade_paths=true to also delete attached paths.",
        {
            "location_id": {"type": "string"},
            "cascade_paths": {"type": "boolean", "default": False},
        },
        required=["location_id"],
    ),
    _tool_def(
        "delete_building",
        "Delete a Building by name or ID (and optionally cascade-delete its locations and attached paths).",
        {
            "building": {"type": "string", "description": "Building short name, full name, or ID."},
            "cascade": {"type": "boolean", "default": True},
        },
        required=["building"],
    ),
    _tool_def(
        "add_path",
        "Add a new Path edge between two existing Locations and save to paths.json.",
        {
            "loc_a_id": {"type": "string"},
            "loc_b_id": {"type": "string"},
            "path_type": {"type": "string", "enum": list(PATH_TYPES)},
            "waypoints": {
                "type": "array",
                "items": {
                    "type": "array",
                    "items": {"type": "number"},
                    "minItems": 2,
                    "maxItems": 2,
                },
                "description": "Intermediate [lat, lng] polyline vertices (omitted for STAIRS).",
            },
            "building": {"type": ["string", "null"], "description": "Optional building name or ID (usually only set for STAIRS)."},
            "path_id": {"type": "string"},
        },
        required=["loc_a_id", "loc_b_id", "path_type"],
    ),
    _tool_def(
        "update_path",
        "Modify an existing Path's path_type, waypoints, endpoints, or building_id and save to paths.json.",
        {
            "path_id": {"type": "string"},
            "path_type": {"type": "string", "enum": list(PATH_TYPES)},
            "waypoints": {
                "type": ["array", "null"],
                "items": {
                    "type": "array",
                    "items": {"type": "number"},
                    "minItems": 2,
                    "maxItems": 2,
                },
            },
            "loc_a_id": {"type": "string"},
            "loc_b_id": {"type": "string"},
            "building": {"type": ["string", "null"]},
        },
        required=["path_id"],
    ),
    _tool_def(
        "delete_path",
        "Delete a Path edge by ID and save to paths.json.",
        {"path_id": {"type": "string"}},
        required=["path_id"],
    ),
    _tool_def(
        "split_path",
        "Split an existing non-stair path at 1 or 2 [lat, lng] points into new portal Location nodes and chained sub-paths (e.g. INSIDE -> BRIDGE -> INSIDE).",
        {
            "path_id": {"type": "string"},
            "split_points": {
                "type": "array",
                "minItems": 1,
                "maxItems": 2,
                "items": {
                    "type": "array",
                    "items": {"type": "number"},
                    "minItems": 2,
                    "maxItems": 2,
                },
            },
            "segment_types": {
                "type": "array",
                "items": {"type": "string", "enum": [t for t in PATH_TYPES if t not in VERTICAL_PATH_TYPES]},
                "description": "Length must be len(split_points) + 1, ordered from loc_a to loc_b.",
            },
            "portal_names": {"type": "array", "items": {"type": "string"}},
            "portal_buildings": {"type": "array", "items": {"type": ["string", "null"]}},
            "portal_floors": {"type": "array", "items": {"type": "integer"}},
        },
        required=["path_id", "split_points", "segment_types"],
    ),
    _tool_def(
        "deduplicate_paths",
        "Detect or remove duplicate undirected edges (such as redundant bidirectional STAIRS records).",
        {
            "path_type": {"type": ["string", "null"], "default": "STAIRS"},
            "dry_run": {"type": "boolean", "default": True},
        },
    ),
    _tool_def(
        "preview_in_studio",
        "Control the live Map Studio browser UI: preview a route, highlight a path/location, or fly to coordinates.",
        {
            "start_building": {"type": "string"},
            "end_building": {"type": "string"},
            "weather": {"type": "string", "enum": ["snowy", "sunny"], "default": "snowy"},
            "path_id": {"type": "string"},
            "location_id": {"type": "string"},
            "lat": {"type": "number"},
            "lng": {"type": "number"},
            "zoom": {"type": "integer"},
        },
    ),
    _tool_def(
        "undo_last_change",
        "Revert the most recent Map Studio mutation (location/path edit, split, delete, or deduplicate).",
        {},
    ),
    _tool_def(
        "list_floor_plans",
        "List calibrated indoor floor plans, optionally filtered by building name or ID.",
        {"building": {"type": "string", "description": "Optional building short name, full name, or ID."}},
    ),
    _tool_def(
        "upsert_floor_plan",
        "Create or update a georeferenced FloorPlan (3 affine corner lat/lng points) in floor_plans.json.",
        {
            "building": {"type": "string"},
            "floor": {"type": "integer"},
            "floor_label": {"type": "string", "description": "Display label e.g. '1F', '2F', 'B'."},
            "image_asset": {"type": "string", "description": "Relative asset path e.g. 'assets/floorplans/B1/1.webp'."},
            "image_width": {"type": "integer"},
            "image_height": {"type": "integer"},
            "top_left": {"type": "array", "items": {"type": "number"}, "minItems": 2, "maxItems": 2},
            "bottom_left": {"type": "array", "items": {"type": "number"}, "minItems": 2, "maxItems": 2},
            "bottom_right": {"type": "array", "items": {"type": "number"}, "minItems": 2, "maxItems": 2},
            "plan_id": {"type": "string"},
        },
        required=["building", "floor", "floor_label", "image_asset", "image_width", "image_height", "top_left", "bottom_left", "bottom_right"],
    ),
    _tool_def(
        "delete_floor_plan",
        "Delete a FloorPlan entry by ID.",
        {"plan_id": {"type": "string"}},
        required=["plan_id"],
    ),
    _tool_def(
        "pixel_to_latlng",
        "Convert a list of [x, y] pixel coordinates on a calibrated floor plan into [lat, lng] coordinates.",
        {
            "building": {"type": "string"},
            "floor": {"type": "integer"},
            "points": {
                "type": "array",
                "items": {"type": "array", "items": {"type": "number"}, "minItems": 2, "maxItems": 2},
            },
        },
        required=["building", "floor", "points"],
    ),
    _tool_def(
        "inspect_building_connections",
        "Inspect a building's floor plans, all existing locations, internal paths, and external cross-building/outdoor paths without reading raw JSON files.",
        {"building": {"type": "string"}},
        required=["building"],
    ),
    _tool_def(
        "bulk_upsert_indoor_graph",
        "Atomically create/update indoor locations (using lat/lng or pixel px/py) and paths for a building, with optional auto-snapping of rooms onto the nearest same-floor corridor edge.",
        {
            "building": {"type": "string"},
            "locations": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "id": {"type": "string"},
                        "temp_id": {"type": "string"},
                        "name": {"type": "string"},
                        "floor": {"type": "integer"},
                        "kind": {"type": "string"},
                        "room_code": {"type": "string"},
                        "lat": {"type": "number"},
                        "lng": {"type": "number"},
                        "px": {"type": "number"},
                        "py": {"type": "number"},
                    },
                },
            },
            "paths": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "loc_a": {"type": "string"},
                        "loc_b": {"type": "string"},
                        "path_type": {"type": "string", "enum": list(PATH_TYPES)},
                        "floor": {"type": "integer"},
                        "waypoints": {"type": "array"},
                        "waypoints_px": {"type": "array"},
                    },
                },
            },
            "remove_location_ids": {"type": "array", "items": {"type": "string"}},
            "remove_path_ids": {"type": "array", "items": {"type": "string"}},
            "auto_snap_rooms": {"type": "boolean", "default": True},
        },
        required=["building"],
    ),
    _tool_def(
        "find_route_locations",
        "Compute exact WatMap A* route between two specific Location IDs (e.g. two rooms across floors/buildings).",
        {
            "start_location_id": {"type": "string"},
            "end_location_id": {"type": "string"},
            "weather": {"type": "string", "enum": ["snowy", "sunny"], "default": "snowy"},
        },
        required=["start_location_id", "end_location_id"],
    ),
]


class MCPDispatcher:
    """Handles MCP JSON-RPC 2.0 requests against a MapStudioStore."""

    def __init__(self, store: MapStudioStore, on_event: EventCallback | None = None) -> None:
        self.store = store
        self.on_event = on_event

    def _emit(self, event_type: str, payload: dict[str, Any]) -> None:
        if self.on_event is not None:
            try:
                self.on_event(event_type, payload)
            except Exception:
                pass

    def handle_message(self, msg: dict[str, Any]) -> dict[str, Any] | None:
        req_id = msg.get("id")
        method = msg.get("method", "")
        params = msg.get("params") or {}

        # Notifications have no id and expect no response
        if req_id is None:
            return None

        try:
            if method == "initialize":
                client_proto = params.get("protocolVersion") or PROTOCOL_VERSION
                return self._ok(
                    req_id,
                    {
                        "protocolVersion": client_proto,
                        "capabilities": {
                            "tools": {"listChanged": False},
                            "resources": {"subscribe": False, "listChanged": False},
                        },
                        "serverInfo": {"name": "watmap-studio", "version": "1.0.0"},
                    },
                )
            if method == "ping":
                return self._ok(req_id, {})
            if method == "tools/list":
                return self._ok(req_id, {"tools": TOOLS})
            if method == "tools/call":
                name = params.get("name", "")
                args = params.get("arguments") or {}
                result_obj = self._call_tool(name, args)
                return self._ok(
                    req_id,
                    {
                        "content": [
                            {
                                "type": "text",
                                "text": json.dumps(result_obj, ensure_ascii=False, indent=2),
                            }
                        ],
                        "isError": False,
                    },
                )
            if method == "resources/list":
                return self._ok(
                    req_id,
                    {
                        "resources": [
                            {
                                "uri": "watmap://summary",
                                "name": "WatMap Campus Summary",
                                "mimeType": "application/json",
                            },
                            {
                                "uri": "watmap://diagnostics",
                                "name": "WatMap Graph Diagnostics",
                                "mimeType": "application/json",
                            },
                            {
                                "uri": "watmap://buildings",
                                "name": "WatMap Buildings List",
                                "mimeType": "application/json",
                            },
                        ]
                    },
                )
            if method == "resources/read":
                uri = params.get("uri", "")
                text = self._read_resource(uri)
                return self._ok(
                    req_id,
                    {
                        "contents": [
                            {
                                "uri": uri,
                                "mimeType": "application/json",
                                "text": text,
                            }
                        ]
                    },
                )
            return self._error(req_id, -32601, f"Method not found: {method}")
        except Exception as exc:
            if method == "tools/call":
                return self._ok(
                    req_id,
                    {
                        "content": [{"type": "text", "text": f"Error: {exc}"}],
                        "isError": True,
                    },
                )
            return self._error(req_id, -32602, str(exc))

    def _read_resource(self, uri: str) -> str:
        self.store.reload_if_changed()
        if uri == "watmap://summary":
            return json.dumps(self.store.get_summary(), ensure_ascii=False, indent=2)
        if uri == "watmap://diagnostics":
            return json.dumps(self.store.run_diagnostics(), ensure_ascii=False, indent=2)
        if uri == "watmap://buildings":
            return json.dumps(self.store.list_buildings(), ensure_ascii=False, indent=2)
        raise ValueError(f"Unknown resource URI: {uri}")

    def _call_tool(self, name: str, args: dict[str, Any]) -> Any:
        self.store.reload_if_changed()

        if name == "get_map_summary":
            return self.store.get_summary()

        if name == "list_buildings":
            return self.store.list_buildings(query=args.get("query"))

        if name == "list_locations":
            return self.store.list_locations(
                building=args.get("building"),
                floor=args.get("floor"),
                only_null_building=bool(args.get("only_null_building", False)),
                query=args.get("query"),
            )

        if name == "list_paths":
            return self.store.list_paths(
                path_type=args.get("path_type"),
                building=args.get("building"),
                location_id=args.get("location_id"),
                limit=int(args.get("limit", 200)),
            )

        if name == "get_path":
            return self.store.get_path(args["path_id"])

        if name == "find_route":
            weather = args.get("weather", "snowy")
            res = self.store.find_route(
                args["start_building"], args["end_building"], weather=weather
            )
            if args.get("preview_in_ui", True) and res.get("found"):
                self._emit(
                    "preview_route",
                    {
                        "source": "mcp",
                        "start": res["start_building"]["name"],
                        "end": res["end_building"]["name"],
                        "weather": weather,
                        "message": f"MCP previewed route {res['start_building']['name']} → {res['end_building']['name']} ({weather})",
                    },
                )
            return res

        if name == "find_route_points":
            weather = args.get("weather", "snowy")
            return self.store.find_route_points(
                float(args["start_lat"]),
                float(args["start_lng"]),
                float(args["end_lat"]),
                float(args["end_lng"]),
                weather=weather,
            )

        if name == "run_diagnostics":
            return self.store.run_diagnostics(
                severity=args.get("severity"),
                code=args.get("code"),
                limit=int(args.get("limit", 200)),
            )

        if name == "add_location":
            loc = self.store.add_location(
                name=args["name"],
                lat=args["lat"],
                lng=args["lng"],
                floor=args.get("floor", 1),
                building=args.get("building"),
                location_id=args.get("location_id"),
                kind=args.get("kind"),
                room_code=args.get("room_code"),
            )
            self._emit(
                "graph_changed",
                {
                    "source": "mcp",
                    "action": "add_location",
                    "entity_type": "location",
                    "entity_id": loc["id"],
                    "focus_latlng": [loc["lat"], loc["lng"]],
                    "message": f"MCP added location {loc['name']}",
                },
            )
            return loc

        if name == "update_location":
            kwargs: dict[str, Any] = {}
            for k in ("name", "lat", "lng", "floor", "building", "kind", "room_code"):
                if k in args:
                    kwargs[k] = args[k]
            loc = self.store.update_location(args["location_id"], **kwargs)
            self._emit(
                "graph_changed",
                {
                    "source": "mcp",
                    "action": "update_location",
                    "entity_type": "location",
                    "entity_id": loc["id"],
                    "focus_latlng": [loc["lat"], loc["lng"]],
                    "message": f"MCP updated location {loc['name']}",
                },
            )
            return loc

        if name == "delete_location":
            res = self.store.delete_location(
                args["location_id"], cascade_paths=bool(args.get("cascade_paths", False))
            )
            self._emit(
                "graph_changed",
                {
                    "source": "mcp",
                    "action": "delete_location",
                    "entity_type": "location",
                    "entity_id": args["location_id"],
                    "message": f"MCP deleted location {res['deleted_location']['name']}",
                },
            )
            return res

        if name == "delete_building":
            res = self.store.delete_building(
                args["building"], cascade=bool(args.get("cascade", True))
            )
            self._emit(
                "graph_changed",
                {
                    "source": "mcp",
                    "action": "delete_building",
                    "entity_type": "building",
                    "entity_id": res["deleted_building"]["id"],
                    "message": f"MCP deleted building {res['deleted_building']['name']}",
                },
            )
            return res

        if name == "add_path":
            path = self.store.add_path(
                loc_a_id=args["loc_a_id"],
                loc_b_id=args["loc_b_id"],
                path_type=args["path_type"],
                waypoints=args.get("waypoints"),
                building=args.get("building"),
                path_id=args.get("path_id"),
            )
            mid = self.store._polyline_midpoint(
                self.store._path_points(path, path["loc_a"], path["loc_b"])
            )
            self._emit(
                "graph_changed",
                {
                    "source": "mcp",
                    "action": "add_path",
                    "entity_type": "path",
                    "entity_id": path["id"],
                    "focus_latlng": mid,
                    "message": f"MCP added {path['path_type']} path {path['loc_a']['name']} ↔ {path['loc_b']['name']}",
                },
            )
            return path

        if name == "update_path":
            kwargs = {}
            for k in ("path_type", "waypoints", "loc_a_id", "loc_b_id", "building"):
                if k in args:
                    kwargs[k] = args[k]
            path = self.store.update_path(args["path_id"], **kwargs)
            mid = self.store._polyline_midpoint(
                self.store._path_points(path, path["loc_a"], path["loc_b"])
            )
            self._emit(
                "graph_changed",
                {
                    "source": "mcp",
                    "action": "update_path",
                    "entity_type": "path",
                    "entity_id": path["id"],
                    "focus_latlng": mid,
                    "message": f"MCP updated path {path['loc_a']['name']} ↔ {path['loc_b']['name']} ({path['path_type']})",
                },
            )
            return path

        if name == "delete_path":
            res = self.store.delete_path(args["path_id"])
            self._emit(
                "graph_changed",
                {
                    "source": "mcp",
                    "action": "delete_path",
                    "entity_type": "path",
                    "entity_id": args["path_id"],
                    "message": f"MCP deleted path {args['path_id'][:8]}",
                },
            )
            return res

        if name == "split_path":
            res = self.store.split_path(
                path_id=args["path_id"],
                split_points=args["split_points"],
                segment_types=args["segment_types"],
                portal_names=args.get("portal_names"),
                portal_buildings=args.get("portal_buildings"),
                portal_floors=args.get("portal_floors"),
            )
            first_loc = res["created_locations"][0] if res["created_locations"] else None
            self._emit(
                "graph_changed",
                {
                    "source": "mcp",
                    "action": "split_path",
                    "entity_type": "path",
                    "entity_id": res["created_paths"][0]["id"] if res["created_paths"] else None,
                    "focus_latlng": [first_loc["lat"], first_loc["lng"]] if first_loc else None,
                    "message": f"MCP split path into {' → '.join(args['segment_types'])}",
                },
            )
            return res

        if name == "deduplicate_paths":
            res = self.store.deduplicate_paths(
                path_type=args.get("path_type", "STAIRS"),
                dry_run=bool(args.get("dry_run", True)),
            )
            if not res["dry_run"] and res["duplicate_count"] > 0:
                self._emit(
                    "graph_changed",
                    {
                        "source": "mcp",
                        "action": "deduplicate_paths",
                        "message": f"MCP removed {res['duplicate_count']} duplicate paths",
                    },
                )
            return res

        if name == "preview_in_studio":
            payload: dict[str, Any] = {"source": "mcp"}
            if args.get("start_building") and args.get("end_building"):
                weather = args.get("weather", "snowy")
                res = self.store.find_route(
                    args["start_building"], args["end_building"], weather=weather
                )
                payload.update(
                    {
                        "start": res["start_building"]["name"],
                        "end": res["end_building"]["name"],
                        "weather": weather,
                        "message": f"MCP focused route {res['start_building']['name']} → {res['end_building']['name']}",
                    }
                )
                self._emit("preview_route", payload)
                return {"preview": "route", "route": res}

            if args.get("path_id"):
                p = self.store.get_path(args["path_id"])
                mid = self.store._polyline_midpoint(
                    self.store._path_points(p, p["loc_a"], p["loc_b"])
                )
                payload.update(
                    {
                        "entity_type": "path",
                        "entity_id": p["id"],
                        "focus_latlng": mid,
                        "zoom": args.get("zoom", 18),
                        "message": f"MCP focused path {p['loc_a']['name']} ↔ {p['loc_b']['name']}",
                    }
                )
                self._emit("focus_entity", payload)
                return {"preview": "path", "path": p}

            if args.get("location_id"):
                locs = [l for l in self.store.locations if l["id"] == args["location_id"]]
                if not locs:
                    raise ValueError(f"Unknown location_id: {args['location_id']}")
                loc = locs[0]
                payload.update(
                    {
                        "entity_type": "location",
                        "entity_id": loc["id"],
                        "focus_latlng": [loc["lat"], loc["lng"]],
                        "zoom": args.get("zoom", 18),
                        "message": f"MCP focused location {loc['name']}",
                    }
                )
                self._emit("focus_entity", payload)
                return {"preview": "location", "location": loc}

            if args.get("lat") is not None and args.get("lng") is not None:
                payload.update(
                    {
                        "focus_latlng": [float(args["lat"]), float(args["lng"])],
                        "zoom": args.get("zoom", 18),
                        "message": "MCP moved Studio viewport",
                    }
                )
                self._emit("focus_entity", payload)
                return {"preview": "viewport", **payload}

            raise ValueError(
                "Provide start_building+end_building, path_id, location_id, or lat+lng."
            )

        if name == "undo_last_change":
            res = self.store.undo()
            self._emit(
                "graph_changed",
                {
                    "source": "mcp",
                    "action": "undo",
                    "message": "MCP undid last change",
                },
            )
            return res

        if name == "list_floor_plans":
            return self.store.list_floor_plans(building=args.get("building"))

        if name == "upsert_floor_plan":
            fp = self.store.upsert_floor_plan(
                building=args["building"],
                floor=args["floor"],
                floor_label=args["floor_label"],
                image_asset=args["image_asset"],
                image_width=args["image_width"],
                image_height=args["image_height"],
                top_left=args["top_left"],
                bottom_left=args["bottom_left"],
                bottom_right=args["bottom_right"],
                plan_id=args.get("plan_id"),
            )
            self._emit(
                "graph_changed",
                {
                    "source": "mcp",
                    "action": "upsert_floor_plan",
                    "entity_type": "floor_plan",
                    "entity_id": fp["id"],
                    "focus_latlng": [
                        (fp["bounds"]["north"] + fp["bounds"]["south"]) / 2.0,
                        (fp["bounds"]["east"] + fp["bounds"]["west"]) / 2.0,
                    ],
                    "message": f"MCP upserted floor plan {fp['id']}",
                },
            )
            return fp

        if name == "delete_floor_plan":
            res = self.store.delete_floor_plan(args["plan_id"])
            self._emit(
                "graph_changed",
                {
                    "source": "mcp",
                    "action": "delete_floor_plan",
                    "entity_type": "floor_plan",
                    "entity_id": args["plan_id"],
                    "message": f"MCP deleted floor plan {args['plan_id']}",
                },
            )
            return res

        if name == "pixel_to_latlng":
            return {
                "building": args["building"],
                "floor": args["floor"],
                "latlngs": self.store.convert_pixel_to_latlng(
                    args["building"], int(args["floor"]), args["points"]
                ),
            }

        if name == "inspect_building_connections":
            return self.store.inspect_building_connections(args["building"])

        if name == "bulk_upsert_indoor_graph":
            res = self.store.bulk_upsert_indoor_graph(
                building=args["building"],
                locations=args.get("locations"),
                paths=args.get("paths"),
                remove_location_ids=args.get("remove_location_ids"),
                remove_path_ids=args.get("remove_path_ids"),
                auto_snap_rooms=bool(args.get("auto_snap_rooms", True)),
            )
            self._emit(
                "graph_changed",
                {
                    "source": "mcp",
                    "action": "bulk_upsert_indoor_graph",
                    "message": f"MCP updated indoor graph for {res['building']} (+{res['created_locations_count']} nodes, +{res['created_paths_count']} paths)",
                },
            )
            return res

        if name == "find_route_locations":
            return self.store.find_route_locations(
                args["start_location_id"],
                args["end_location_id"],
                weather=args.get("weather", "snowy"),
            )

        raise ValueError(f"Unknown tool: {name}")

    @staticmethod
    def _ok(req_id: Any, result: Any) -> dict[str, Any]:
        return {"jsonrpc": "2.0", "id": req_id, "result": result}

    @staticmethod
    def _error(req_id: Any, code: int, message: str) -> dict[str, Any]:
        return {"jsonrpc": "2.0", "id": req_id, "error": {"code": code, "message": message}}
