"""Core data store, exact WatMap routing, diagnostics, and graph mutations."""

from __future__ import annotations

import copy
import heapq
import json
import math
import os
import threading
import time
import uuid
from collections import Counter, defaultdict, deque
from pathlib import Path
from typing import Any

PATH_OUTSIDE = "OUTSIDE"
PATH_INSIDE = "INSIDE"
PATH_STAIRS = "STAIRS"
PATH_ELEVATOR = "ELEVATOR"
PATH_TUNNEL = "TUNNEL"
PATH_BRIDGE = "BRIDGE"
PATH_BRIEFLY_OUTSIDE = "BRIEFLY_OUTSIDE"

VERTICAL_PATH_TYPES = (PATH_STAIRS, PATH_ELEVATOR)

PATH_TYPES = (
    PATH_OUTSIDE,
    PATH_INSIDE,
    PATH_STAIRS,
    PATH_ELEVATOR,
    PATH_TUNNEL,
    PATH_BRIDGE,
    PATH_BRIEFLY_OUTSIDE,
)

# Exact constants from lib/frontend/app_strings.dart
STAIRS_COST = 30.0
ELEVATOR_COST = 25.0
OUTSIDE_COST_MULTIPLIER = 4.0
WALK_SPEED = 1.5  # meters per second
EARTH_RADIUS_M = 6371000.0
HUB_PROXIMITY_METERS = 5.0


def compute_floor_plan_bounds(
    top_left: list[float],
    bottom_left: list[float],
    bottom_right: list[float],
) -> dict[str, float]:
    """Compute bounding box across all 4 affine corners matching RotatedOverlayImage."""
    tr_lat = float(top_left[0]) - float(bottom_left[0]) + float(bottom_right[0])
    tr_lng = float(top_left[1]) - float(bottom_left[1]) + float(bottom_right[1])
    lats = [float(top_left[0]), float(bottom_left[0]), float(bottom_right[0]), tr_lat]
    lngs = [float(top_left[1]), float(bottom_left[1]), float(bottom_right[1]), tr_lng]
    return {
        "north": round(max(lats), 7),
        "south": round(min(lats), 7),
        "east": round(max(lngs), 7),
        "west": round(min(lngs), 7),
    }


def pixel_to_latlng(plan: dict[str, Any], x: float, y: float) -> list[float]:
    """Convert pixel coordinates (x, y) in a calibrated FloorPlan to [lat, lng]."""
    corners = plan["corners"]
    tl = corners["top_left"]
    bl = corners["bottom_left"]
    br = corners["bottom_right"]
    w = float(plan["image_width"])
    h = float(plan["image_height"])
    s = float(x) / w if w > 0 else 0.0
    t = float(y) / h if h > 0 else 0.0
    lat = float(tl[0]) + s * (float(br[0]) - float(bl[0])) + t * (float(bl[0]) - float(tl[0]))
    lng = float(tl[1]) + s * (float(br[1]) - float(bl[1])) + t * (float(bl[1]) - float(tl[1]))
    return [round(lat, 7), round(lng, 7)]


def _default_data_dir() -> Path:
    env_dir = os.environ.get("WATMAP_DATA_DIR")
    if env_dir:
        return Path(env_dir).resolve()
    return (Path(__file__).resolve().parents[2] / "assets" / "data").resolve()


def haversine_meters(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """Great-circle distance in meters matching latlong2 Distance/Haversine."""
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lng2 - lng1)
    a = (
        math.sin(dphi / 2.0) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2.0) ** 2
    )
    return 2.0 * EARTH_RADIUS_M * math.atan2(math.sqrt(a), math.sqrt(max(0.0, 1.0 - a)))


def _type_multiplier(path_type: str, weather: str) -> float:
    if weather == "sunny":
        return 1.0
    if path_type in (PATH_INSIDE, PATH_TUNNEL, PATH_BRIDGE):
        return 1.0
    if path_type == PATH_BRIEFLY_OUTSIDE:
        return 1.0 + (OUTSIDE_COST_MULTIPLIER - 1.0) * 0.2
    return OUTSIDE_COST_MULTIPLIER


def _project_point_onto_polyline(
    point: tuple[float, float], polyline: list[tuple[float, float]]
) -> tuple[float, float, int]:
    """Return (arc_pos_meters, perp_dist_meters, seg_index) for point onto polyline."""
    if len(polyline) < 2:
        return 0.0, 0.0, 0
    ref_lat = sum(p[0] for p in polyline) / len(polyline)
    cos_lat = math.cos(math.radians(ref_lat))
    m_per_lat = 111320.0
    m_per_lng = 111320.0 * cos_lat

    def to_xy(p: tuple[float, float]) -> tuple[float, float]:
        return ((p[1] - polyline[0][1]) * m_per_lng, (p[0] - polyline[0][0]) * m_per_lat)

    px, py = to_xy(point)
    best_dist_sq = float("inf")
    best_arc = 0.0
    best_seg = 0
    cum_arc = 0.0

    for idx in range(len(polyline) - 1):
        ax, ay = to_xy(polyline[idx])
        bx, by = to_xy(polyline[idx + 1])
        dx, dy = bx - ax, by - ay
        seg_len_sq = dx * dx + dy * dy
        seg_len = math.sqrt(seg_len_sq)
        if seg_len_sq <= 1e-12:
            t = 0.0
        else:
            t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / seg_len_sq))
        cx, cy = ax + t * dx, ay + t * dy
        dist_sq = (px - cx) ** 2 + (py - cy) ** 2
        if dist_sq < best_dist_sq:
            best_dist_sq = dist_sq
            best_arc = cum_arc + t * seg_len
            best_seg = idx
        cum_arc += seg_len

    return best_arc, math.sqrt(best_dist_sq), best_seg


def _split_polyline_at_projection(
    lat: float,
    lng: float,
    pts: list[list[float]],
) -> dict[str, Any]:
    """Project (lat, lng) orthogonally onto polyline pts and return split halves."""
    if len(pts) < 2:
        p0 = pts[0] if pts else [lat, lng]
        d = haversine_meters(lat, lng, p0[0], p0[1])
        return {
            "proj": [p0[0], p0[1]],
            "perp_m": d,
            "arc_m": 0.0,
            "total_m": 0.0,
            "to_a": [[p0[0], p0[1]]],
            "to_b": [[p0[0], p0[1]]],
            "len_a": 0.0,
            "len_b": 0.0,
            "seg_idx": 0,
            "seg_t": 0.0,
        }

    ref_lat = sum(p[0] for p in pts) / len(pts)
    cos_lat = math.cos(math.radians(ref_lat))
    m_per_lat = 111320.0
    m_per_lng = 111320.0 * cos_lat

    def to_xy(p: list[float]) -> tuple[float, float]:
        return ((p[1] - pts[0][1]) * m_per_lng, (p[0] - pts[0][0]) * m_per_lat)

    px, py = (lng - pts[0][1]) * m_per_lng, (lat - pts[0][0]) * m_per_lat
    best_dist_sq = float("inf")
    best_seg = 0
    best_t = 0.0
    best_proj = [pts[0][0], pts[0][1]]

    for idx in range(len(pts) - 1):
        ax, ay = to_xy(pts[idx])
        bx, by = to_xy(pts[idx + 1])
        dx, dy = bx - ax, by - ay
        seg_len_sq = dx * dx + dy * dy
        if seg_len_sq <= 1e-12:
            t = 0.0
        else:
            t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / seg_len_sq))
        cx, cy = ax + t * dx, ay + t * dy
        dist_sq = (px - cx) ** 2 + (py - cy) ** 2
        if dist_sq < best_dist_sq:
            best_dist_sq = dist_sq
            best_seg = idx
            best_t = t
            best_proj = [
                round(pts[idx][0] + (pts[idx + 1][0] - pts[idx][0]) * t, 7),
                round(pts[idx][1] + (pts[idx + 1][1] - pts[idx][1]) * t, 7),
            ]

    def _poly_m(poly: list[list[float]]) -> float:
        return sum(
            haversine_meters(poly[i][0], poly[i][1], poly[i + 1][0], poly[i + 1][1])
            for i in range(len(poly) - 1)
        )

    def _dedup_pts(poly: list[list[float]]) -> list[list[float]]:
        out: list[list[float]] = []
        for p in poly:
            if not out or abs(out[-1][0] - p[0]) > 1e-8 or abs(out[-1][1] - p[1]) > 1e-8:
                out.append(p)
        return out

    prefix_to_proj = _dedup_pts(pts[: best_seg + 1] + [best_proj])
    to_a = list(reversed(prefix_to_proj))
    to_b = _dedup_pts([best_proj] + pts[best_seg + 1 :])
    len_a = _poly_m(to_a)
    len_b = _poly_m(to_b)
    perp_m = haversine_meters(lat, lng, best_proj[0], best_proj[1])

    return {
        "proj": best_proj,
        "perp_m": perp_m,
        "arc_m": len_a,
        "total_m": len_a + len_b,
        "to_a": to_a,
        "to_b": to_b,
        "len_a": len_a,
        "len_b": len_b,
        "seg_idx": best_seg,
        "seg_t": best_t,
    }


def _sub_polyline(
    pts: list[list[float]],
    proj_s: dict[str, Any],
    proj_e: dict[str, Any],
) -> list[list[float]]:
    """Extract sub-polyline from proj_s to proj_e along pts."""
    a_gt_b = proj_s["arc_m"] > proj_e["arc_m"]
    first_p, second_p = (proj_e, proj_s) if a_gt_b else (proj_s, proj_e)
    sub: list[list[float]] = [first_p["proj"]]
    for k in range(first_p["seg_idx"] + 1, second_p["seg_idx"] + 1):
        sub.append(pts[k])
    sub.append(second_p["proj"])
    if a_gt_b:
        sub.reverse()
    out: list[list[float]] = []
    for p in sub:
        if not out or abs(out[-1][0] - p[0]) > 1e-8 or abs(out[-1][1] - p[1]) > 1e-8:
            out.append(p)
    return out


class MapStudioStore:
    """Thread-safe JSON-backed WatMap campus graph store with routing & diagnostics."""

    def __init__(self, data_dir: str | Path | None = None) -> None:
        self.data_dir = Path(data_dir).resolve() if data_dir else _default_data_dir()
        self._lock = threading.RLock()
        self.buildings: list[dict[str, Any]] = []
        self.locations: list[dict[str, Any]] = []
        self.paths: list[dict[str, Any]] = []
        self.floor_plans: list[dict[str, Any]] = []
        self._undo_stack: deque[
            tuple[
                list[dict[str, Any]],
                list[dict[str, Any]],
                list[dict[str, Any]],
                list[dict[str, Any]],
            ]
        ] = deque(maxlen=30)
        self._file_sigs: dict[str, tuple[int, int]] = {}
        self.revision = 0
        self.load()

    @property
    def buildings_file(self) -> Path:
        return self.data_dir / "buildings.json"

    @property
    def locations_file(self) -> Path:
        return self.data_dir / "locations.json"

    @property
    def paths_file(self) -> Path:
        return self.data_dir / "paths.json"

    @property
    def floor_plans_file(self) -> Path:
        return self.data_dir / "floor_plans.json"

    def _current_sigs(self) -> dict[str, tuple[int, int]]:
        sigs: dict[str, tuple[int, int]] = {}
        for p in (self.buildings_file, self.locations_file, self.paths_file):
            st = p.stat()
            sigs[p.name] = (st.st_mtime_ns, st.st_size)
        if self.floor_plans_file.exists():
            st = self.floor_plans_file.stat()
            sigs[self.floor_plans_file.name] = (st.st_mtime_ns, st.st_size)
        else:
            sigs[self.floor_plans_file.name] = (0, 0)
        return sigs

    def load(self) -> None:
        with self._lock:
            self.buildings = json.loads(self.buildings_file.read_text(encoding="utf-8"))
            self.locations = json.loads(self.locations_file.read_text(encoding="utf-8"))
            self.paths = json.loads(self.paths_file.read_text(encoding="utf-8"))
            self.floor_plans = (
                json.loads(self.floor_plans_file.read_text(encoding="utf-8"))
                if self.floor_plans_file.exists()
                else []
            )
            self._file_sigs = self._current_sigs()
            self.revision += 1

    def reload_if_changed(self) -> bool:
        with self._lock:
            try:
                sigs = self._current_sigs()
                if sigs != self._file_sigs:
                    self.buildings = json.loads(self.buildings_file.read_text(encoding="utf-8"))
                    self.locations = json.loads(self.locations_file.read_text(encoding="utf-8"))
                    self.paths = json.loads(self.paths_file.read_text(encoding="utf-8"))
                    self.floor_plans = (
                        json.loads(self.floor_plans_file.read_text(encoding="utf-8"))
                        if self.floor_plans_file.exists()
                        else []
                    )
                    self._file_sigs = sigs
                    self.revision += 1
                    return True
            except (FileNotFoundError, PermissionError, json.JSONDecodeError):
                return False
            return False

    def _push_undo(self) -> None:
        self._undo_stack.append(
            (
                copy.deepcopy(self.buildings),
                copy.deepcopy(self.locations),
                copy.deepcopy(self.paths),
                copy.deepcopy(self.floor_plans),
            )
        )

    def _save(self) -> None:
        self.buildings.sort(key=lambda item: item["name"])
        self.locations.sort(key=lambda item: item["name"])
        self.paths.sort(key=lambda item: item["id"])
        self.floor_plans.sort(key=lambda item: (item["building_name"], int(item["floor"])))

        targets: list[tuple[Path, Any]] = [
            (self.buildings_file, self.buildings),
            (self.locations_file, self.locations),
            (self.paths_file, self.paths),
        ]
        if self.floor_plans or self.floor_plans_file.exists():
            targets.append((self.floor_plans_file, self.floor_plans))

        for target, payload in targets:
            text = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
            if target.exists():
                try:
                    if target.read_text(encoding="utf-8") == text:
                        continue
                except OSError:
                    pass
            tmp = target.with_suffix(".json.tmp")
            tmp.write_text(text, encoding="utf-8")
            for attempt in range(10):
                try:
                    os.replace(tmp, target)
                    break
                except PermissionError:
                    if attempt == 9:
                        raise
                    time.sleep(0.03)

        self._file_sigs = self._current_sigs()
        self.revision += 1

    def undo(self) -> dict[str, Any]:
        with self._lock:
            if not self._undo_stack:
                raise ValueError("Nothing to undo.")
            b, l, p, fp = self._undo_stack.pop()
            self.buildings = b
            self.locations = l
            self.paths = p
            self.floor_plans = fp
            self._save()
            return {
                "undone": True,
                "undo_depth": len(self._undo_stack),
                "summary": self.get_summary(),
            }

    def _indexes(self) -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, Any]], dict[str, dict[str, Any]]]:
        b_by_id = {b["id"]: b for b in self.buildings}
        l_by_id = {l["id"]: l for l in self.locations}
        p_by_id = {p["id"]: p for p in self.paths}
        return b_by_id, l_by_id, p_by_id

    def _resolve_building(self, building_ref: str | None) -> dict[str, Any] | None:
        if building_ref is None or str(building_ref).strip() == "":
            return None
        key = str(building_ref).strip()
        for b in self.buildings:
            if b["id"] == key:
                return b
        lower = key.lower()
        for b in self.buildings:
            if b["name"].lower() == lower:
                return b
        for b in self.buildings:
            if b["full_name"].lower() == lower:
                return b
        raise ValueError(f"Unknown building: {building_ref!r}")

    def _get_location_from_building(self, building: dict[str, Any]) -> dict[str, Any] | None:
        bid = building["id"]
        main_floor = int(building.get("main_floor", 1))
        candidates = [loc for loc in self.locations if loc.get("building_id") == bid]
        if not candidates:
            return None

        on_main = [loc for loc in candidates if int(loc.get("floor", 0)) == main_floor]
        if on_main:
            # Prefer explicit hub / canonical <NAME>-F<floor>, else closest to building coordinates
            expected_name = f"{building['name']}-F{main_floor}".lower()
            for loc in on_main:
                if loc.get("kind") == "hub" or loc["name"].lower() == expected_name:
                    return loc
            on_main.sort(
                key=lambda loc: haversine_meters(
                    building["lat"], building["lng"], loc["lat"], loc["lng"]
                )
            )
            return on_main[0]

        candidates.sort(
            key=lambda loc: haversine_meters(
                building["lat"], building["lng"], loc["lat"], loc["lng"]
            )
        )
        return candidates[0]

    def _path_waypoints(self, path: dict[str, Any], reverse: bool = False) -> list[list[float]]:
        route_obj = path.get("route")
        pts: list[list[float]] = []
        if isinstance(route_obj, dict) and isinstance(route_obj.get("route"), list):
            pts = [[float(p[0]), float(p[1])] for p in route_obj["route"]]
        if reverse:
            pts = list(reversed(pts))
        return pts

    def _path_points(
        self, path: dict[str, Any], loc_a: dict[str, Any], loc_b: dict[str, Any], reverse: bool = False
    ) -> list[list[float]]:
        if path["path_type"] in VERTICAL_PATH_TYPES:
            return []
        wps = self._path_waypoints(path, reverse=reverse)
        return [[loc_a["lat"], loc_a["lng"]], *wps, [loc_b["lat"], loc_b["lng"]]]

    def _path_cost(
        self, path: dict[str, Any], loc_a: dict[str, Any], loc_b: dict[str, Any], weather: str
    ) -> float:
        if path["path_type"] == PATH_STAIRS:
            return abs(int(loc_a.get("floor", 0)) - int(loc_b.get("floor", 0))) * STAIRS_COST
        if path["path_type"] == PATH_ELEVATOR:
            return abs(int(loc_a.get("floor", 0)) - int(loc_b.get("floor", 0))) * ELEVATOR_COST
        dist = self._path_meters(path, loc_a, loc_b)
        return dist * _type_multiplier(path["path_type"], weather)

    def _path_meters(
        self, path: dict[str, Any], loc_a: dict[str, Any], loc_b: dict[str, Any]
    ) -> float:
        if path["path_type"] in VERTICAL_PATH_TYPES:
            return 0.0
        pts = self._path_points(path, loc_a, loc_b)
        total = 0.0
        for i in range(len(pts) - 1):
            total += haversine_meters(pts[i][0], pts[i][1], pts[i + 1][0], pts[i + 1][1])
        return total

    def _path_seconds(
        self, path: dict[str, Any], loc_a: dict[str, Any], loc_b: dict[str, Any]
    ) -> float:
        if path["path_type"] == PATH_STAIRS:
            diff = abs(int(loc_a.get("floor", 0)) - int(loc_b.get("floor", 0)))
            return 50.0 + max(0, diff - 1) * 30.0
        if path["path_type"] == PATH_ELEVATOR:
            diff = abs(int(loc_a.get("floor", 0)) - int(loc_b.get("floor", 0)))
            return 40.0 + max(0, diff - 1) * 15.0
        return self._path_meters(path, loc_a, loc_b) / WALK_SPEED

    @staticmethod
    def _polyline_midpoint(points: list[list[float]]) -> list[float] | None:
        if not points:
            return None
        if len(points) == 1:
            return points[0]
        seg_lens: list[float] = []
        total = 0.0
        for i in range(len(points) - 1):
            d = haversine_meters(points[i][0], points[i][1], points[i + 1][0], points[i + 1][1])
            seg_lens.append(d)
            total += d
        if total <= 0:
            return points[len(points) // 2]
        half = total / 2.0
        walked = 0.0
        for i, d in enumerate(seg_lens):
            if walked + d >= half and d > 0:
                t = (half - walked) / d
                return [
                    points[i][0] + (points[i + 1][0] - points[i][0]) * t,
                    points[i][1] + (points[i + 1][1] - points[i][1]) * t,
                ]
            walked += d
        return points[len(points) // 2]

    @staticmethod
    def _format_step_text(path_type: str, loc_b: dict[str, Any]) -> tuple[str, str, bool]:
        """Format a single destination step, handling null-building outdoor nodes gracefully."""
        name_short = loc_b["name"].split("-")[0] if loc_b.get("building_id") else loc_b["name"]
        if loc_b.get("room_code"):
            name_short = f"{name_short} {loc_b['room_code']}"
        if path_type == PATH_STAIRS:
            return ("climb to", f"{name_short} (floor {loc_b.get('floor', 0)})", False)
        if path_type == PATH_ELEVATOR:
            return ("Take elevator to", f"{name_short} (floor {loc_b.get('floor', 0)})", False)
        if path_type == PATH_BRIDGE:
            return ("Take bridge to", name_short, False)
        if path_type == PATH_TUNNEL:
            return ("Take tunnel to", name_short, False)
        if path_type == PATH_OUTSIDE:
            return ("Walk outside to", name_short, False)
        if path_type == PATH_INSIDE:
            return ("Go straight through to", name_short, False)
        if path_type == PATH_BRIEFLY_OUTSIDE:
            return ("Go briefly outside to", name_short, False)
        return ("Unknown path type", name_short, False)

    def _is_building_hub(self, loc: dict[str, Any], b_by_id: dict[str, dict[str, Any]]) -> bool:
        bid = loc.get("building_id")
        if not bid or bid not in b_by_id:
            return False
        if loc.get("kind") == "hub":
            return True
        b = b_by_id[bid]
        return haversine_meters(loc["lat"], loc["lng"], b["lat"], b["lng"]) <= HUB_PROXIMITY_METERS

    def get_summary(self) -> dict[str, Any]:
        with self._lock:
            type_counts = Counter(p["path_type"] for p in self.paths)
            null_loc_count = sum(1 for loc in self.locations if loc.get("building_id") is None)
            return {
                "data_dir": str(self.data_dir),
                "revision": self.revision,
                "undo_depth": len(self._undo_stack),
                "buildings_count": len(self.buildings),
                "locations_count": len(self.locations),
                "paths_count": len(self.paths),
                "floor_plans_count": len(self.floor_plans),
                "null_building_locations_count": null_loc_count,
                "path_type_counts": dict(sorted(type_counts.items())),
            }

    def get_state_payload(self) -> dict[str, Any]:
        with self._lock:
            return {
                "summary": self.get_summary(),
                "buildings": self.buildings,
                "locations": self.locations,
                "paths": self.paths,
                "floor_plans": self.floor_plans,
                "diagnostics": self.run_diagnostics(),
            }

    def list_buildings(self, query: str | None = None) -> list[dict[str, Any]]:
        with self._lock:
            q = (query or "").strip().lower()
            loc_counts = Counter(loc.get("building_id") for loc in self.locations)
            results = []
            for b in self.buildings:
                if q and q not in b["name"].lower() and q not in b["full_name"].lower():
                    continue
                results.append(
                    {
                        **b,
                        "locations_count": loc_counts.get(b["id"], 0),
                    }
                )
            return results

    def list_locations(
        self,
        building: str | None = None,
        floor: int | None = None,
        only_null_building: bool = False,
        query: str | None = None,
    ) -> list[dict[str, Any]]:
        with self._lock:
            b_by_id, _, _ = self._indexes()
            target_bid = None
            if building is not None and building.strip() != "":
                resolved = self._resolve_building(building)
                target_bid = resolved["id"] if resolved else None
            q = (query or "").strip().lower()
            out = []
            for loc in self.locations:
                if only_null_building and loc.get("building_id") is not None:
                    continue
                if target_bid is not None and loc.get("building_id") != target_bid:
                    continue
                if floor is not None and int(loc.get("floor", 0)) != int(floor):
                    continue
                if q and q not in loc["name"].lower() and q not in loc["id"].lower():
                    continue
                b = b_by_id.get(loc.get("building_id") or "")
                out.append(
                    {
                        **loc,
                        "building_name": b["name"] if b else None,
                        "is_hub": self._is_building_hub(loc, b_by_id),
                    }
                )
            return out

    def list_paths(
        self,
        path_type: str | None = None,
        building: str | None = None,
        location_id: str | None = None,
        limit: int = 500,
    ) -> list[dict[str, Any]]:
        with self._lock:
            b_by_id, l_by_id, _ = self._indexes()
            target_bid = None
            if building is not None and building.strip() != "":
                resolved = self._resolve_building(building)
                target_bid = resolved["id"] if resolved else None
            out = []
            for p in self.paths:
                if path_type and p["path_type"] != path_type:
                    continue
                la = l_by_id.get(p["loc_a_id"])
                lb = l_by_id.get(p["loc_b_id"])
                if target_bid is not None:
                    if (
                        p.get("building_id") != target_bid
                        and (la is None or la.get("building_id") != target_bid)
                        and (lb is None or lb.get("building_id") != target_bid)
                    ):
                        continue
                if location_id and p["loc_a_id"] != location_id and p["loc_b_id"] != location_id:
                    continue
                wps = self._path_waypoints(p)
                meters = self._path_meters(p, la, lb) if (la and lb) else 0.0
                out.append(
                    {
                        "id": p["id"],
                        "loc_a_id": p["loc_a_id"],
                        "loc_b_id": p["loc_b_id"],
                        "loc_a_name": la["name"] if la else None,
                        "loc_b_name": lb["name"] if lb else None,
                        "loc_a_building": b_by_id[la["building_id"]]["name"]
                        if la and la.get("building_id") in b_by_id
                        else None,
                        "loc_b_building": b_by_id[lb["building_id"]]["name"]
                        if lb and lb.get("building_id") in b_by_id
                        else None,
                        "path_type": p["path_type"],
                        "building_id": p.get("building_id"),
                        "waypoint_count": len(wps),
                        "waypoints": wps,
                        "meters": round(meters, 2),
                    }
                )
                if len(out) >= limit:
                    break
            return out

    def get_path(self, path_id: str) -> dict[str, Any]:
        with self._lock:
            b_by_id, l_by_id, p_by_id = self._indexes()
            if path_id not in p_by_id:
                raise ValueError(f"Unknown path_id: {path_id}")
            p = p_by_id[path_id]
            la = l_by_id.get(p["loc_a_id"])
            lb = l_by_id.get(p["loc_b_id"])
            wps = self._path_waypoints(p)
            return {
                **p,
                "loc_a": la,
                "loc_b": lb,
                "loc_a_building": b_by_id[la["building_id"]]["name"]
                if la and la.get("building_id") in b_by_id
                else None,
                "loc_b_building": b_by_id[lb["building_id"]]["name"]
                if lb and lb.get("building_id") in b_by_id
                else None,
                "waypoints": wps,
                "meters": round(self._path_meters(p, la, lb), 2) if (la and lb) else 0.0,
                "straight_meters": round(
                    haversine_meters(la["lat"], la["lng"], lb["lat"], lb["lng"]), 2
                )
                if (la and lb)
                else 0.0,
            }

    def _a_star_multi(
        self,
        start_weights: dict[str, float],
        goal_weights: dict[str, float],
        weather: str,
    ) -> tuple[str | None, str | None, list[tuple[str, str, dict[str, Any], bool]]]:
        """Multi-source, multi-target A* returning (start_id, goal_id, edge_chain)."""
        _, l_by_id, _ = self._indexes()
        if not start_weights or not goal_weights:
            return None, None, []

        adj: dict[str, list[tuple[str, float, dict[str, Any], bool]]] = defaultdict(list)
        for p in self.paths:
            la = l_by_id.get(p["loc_a_id"])
            lb = l_by_id.get(p["loc_b_id"])
            if not la or not lb:
                continue
            cost = self._path_cost(p, la, lb, weather)
            adj[la["id"]].append((lb["id"], cost, p, False))
            adj[lb["id"]].append((la["id"], cost, p, True))

        goal_pts = [(l_by_id[gid]["lat"], l_by_id[gid]["lng"], gw) for gid, gw in goal_weights.items() if gid in l_by_id]

        def heuristic(lid: str) -> float:
            loc = l_by_id[lid]
            return min(
                haversine_meters(loc["lat"], loc["lng"], glat, glng) + gw
                for glat, glng, gw in goal_pts
            )

        SUPER_GOAL = "__GOAL__"
        dist: dict[str, float] = {}
        origin: dict[str, str] = {}
        prev_loc: dict[str, str | None] = {}
        prev_edge: dict[str, tuple[dict[str, Any], bool]] = {}
        pq: list[tuple[float, str]] = []
        visited: set[str] = set()

        for sid, sw in start_weights.items():
            if sid not in l_by_id:
                continue
            dist[sid] = sw
            origin[sid] = sid
            prev_loc[sid] = None
            heapq.heappush(pq, (sw + heuristic(sid), sid))

        best_goal_node: str | None = None
        while pq:
            _, cur = heapq.heappop(pq)
            if cur in visited:
                continue
            visited.add(cur)

            if cur == SUPER_GOAL:
                break

            cur_dist = dist[cur]
            if cur in goal_weights:
                goal_total = cur_dist + goal_weights[cur]
                if goal_total < dist.get(SUPER_GOAL, float("inf")):
                    dist[SUPER_GOAL] = goal_total
                    best_goal_node = cur
                    heapq.heappush(pq, (goal_total, SUPER_GOAL))

            for nxt, edge_cost, path_obj, reversed_flag in adj.get(cur, ()):
                alt = cur_dist + edge_cost
                if alt < dist.get(nxt, float("inf")):
                    dist[nxt] = alt
                    origin[nxt] = origin[cur]
                    prev_loc[nxt] = cur
                    prev_edge[nxt] = (path_obj, reversed_flag)
                    heapq.heappush(pq, (alt + heuristic(nxt), nxt))

        if best_goal_node is None:
            return None, None, []

        start_node = origin[best_goal_node]
        chain: list[tuple[str, str, dict[str, Any], bool]] = []
        at = best_goal_node
        while at != start_node:
            p_node = prev_loc[at]
            assert p_node is not None
            edge_obj, rev_flag = prev_edge[at]
            chain.append((p_node, at, edge_obj, rev_flag))
            at = p_node
        chain.reverse()
        return start_node, best_goal_node, chain

    def _build_route_result(
        self,
        chain: list[tuple[str, str, dict[str, Any], bool]],
        weather: str,
        *,
        start_building: dict[str, Any] | None = None,
        end_building: dict[str, Any] | None = None,
        start_location: dict[str, Any] | None = None,
        end_location: dict[str, Any] | None = None,
        prepend_segments: list[dict[str, Any]] | None = None,
        append_segments: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        b_by_id, l_by_id, _ = self._indexes()

        segments: list[dict[str, Any]] = []
        steps: list[dict[str, Any]] = []
        route_issues: list[dict[str, Any]] = []
        total_meters = 0.0
        total_seconds = 0.0
        stairs_count = 0
        bridge_tunnel_count = 0
        pre_segs = prepend_segments or []
        post_segs = append_segments or []

        for ps in pre_segs:
            segments.append(ps)
            total_meters += ps["meters"]
            total_seconds += ps["seconds"]

        first_loc = (
            start_location
            if start_location is not None and not start_location.get("building_id")
            else (
                l_by_id[chain[0][0]]
                if chain
                else (start_location or (pre_segs[0]["loc_a"] if pre_segs else None))
            )
        )
        if first_loc is not None:
            steps.append(
                {
                    "prefix": "Start at",
                    "highlight": (
                        f"{first_loc['name'].split('-')[0]} {first_loc['room_code']} (floor {first_loc.get('floor', 0)})"
                        if first_loc.get("building_id") and first_loc.get("room_code")
                        else (
                            f"{first_loc['name'].split('-')[0]}(floor {first_loc.get('floor', 0)})"
                            if first_loc.get("building_id")
                            else first_loc["name"]
                        )
                    ),
                    "path_type": None,
                    "is_start": True,
                    "is_end": False,
                }
            )

        step_num = 1
        if pre_segs:
            dest = pre_segs[-1]["loc_b"]
            dname = dest["name"].split("-")[0] if dest.get("building_id") else dest["name"]
            if dest["id"] != (first_loc or {}).get("id"):
                steps.append(
                    {
                        "prefix": f"{step_num}. Walk outside to",
                        "highlight": dname,
                        "path_type": PATH_OUTSIDE,
                        "is_start": False,
                        "is_end": False,
                    }
                )
                step_num += 1

        intermediate_hubs_visited: set[str] = set()
        start_bid = start_building["id"] if start_building else None
        end_bid = end_building["id"] if end_building else None

        for idx, (aid, bid, path_obj, rev_flag) in enumerate(chain):
            la = l_by_id[aid]
            lb = l_by_id[bid]
            ptype = path_obj["path_type"]
            pts = self._path_points(path_obj, la, lb, reverse=rev_flag)
            meters = self._path_meters(path_obj, la, lb)
            straight = haversine_meters(la["lat"], la["lng"], lb["lat"], lb["lng"])
            seconds = self._path_seconds(path_obj, la, lb)
            total_meters += meters
            total_seconds += seconds
            if ptype in VERTICAL_PATH_TYPES:
                stairs_count += 1
            if ptype in (PATH_BRIDGE, PATH_TUNNEL):
                bridge_tunnel_count += 1

            midpoint = self._polyline_midpoint(pts) if pts else None
            segments.append(
                {
                    "path_id": path_obj["id"],
                    "path_type": ptype,
                    "reversed": rev_flag,
                    "loc_a": la,
                    "loc_b": lb,
                    "points": pts,
                    "midpoint": midpoint,
                    "meters": round(meters, 2),
                    "straight_meters": round(straight, 2),
                    "seconds": round(seconds, 1),
                    "dropped_by_formatter": False,
                }
            )

            if ptype in (PATH_BRIDGE, PATH_TUNNEL):
                if self._is_building_hub(la, b_by_id) or self._is_building_hub(lb, b_by_id):
                    route_issues.append(
                        {
                            "code": "BRIDGE_OR_TUNNEL_FROM_HUB",
                            "severity": "warning",
                            "path_id": path_obj["id"],
                            "title": f"{ptype} spans from building hub ({la['name']} ↔ {lb['name']})",
                            "detail": "Indoor corridor is styled as bridge/tunnel instead of splitting into INSIDE + portal.",
                            "focus_latlng": midpoint or [la["lat"], la["lng"]],
                        }
                    )
                if meters < 5.0:
                    route_issues.append(
                        {
                            "code": "BADGE_HIDDEN_UNDER_5M",
                            "severity": "info",
                            "path_id": path_obj["id"],
                            "title": f"{ptype} badge hidden (<5m: {meters:.1f}m)",
                            "detail": "Bridge/tunnel segment is shorter than 5m.",
                            "focus_latlng": midpoint or [la["lat"], la["lng"]],
                        }
                    )

            if (
                idx < len(chain) - 1
                and lb.get("building_id")
                and lb["building_id"] not in (start_bid, end_bid)
                and self._is_building_hub(lb, b_by_id)
            ):
                b_mid = b_by_id[lb["building_id"]]
                if b_mid["id"] not in intermediate_hubs_visited:
                    intermediate_hubs_visited.add(b_mid["id"])
                    route_issues.append(
                        {
                            "code": "BYPASS_THROUGH_HUB",
                            "severity": "info",
                            "location_id": lb["id"],
                            "title": f"Route passes through {b_mid['name']} hub ({lb['name']})",
                            "detail": "Bypassing a building routes into its center marker instead of edge portals.",
                            "focus_latlng": [lb["lat"], lb["lng"]],
                        }
                    )

        ci = 0
        while ci < len(chain):
            aid, bid, path_obj, _ = chain[ci]
            la = l_by_id[aid]
            lb = l_by_id[bid]
            ptype = path_obj["path_type"]

            if ptype in (PATH_TUNNEL, PATH_BRIDGE):
                cj = ci
                while (
                    cj + 1 < len(chain)
                    and l_by_id[chain[cj][1]].get("building_id") is None
                    and chain[cj + 1][2]["path_type"] == ptype
                ):
                    cj += 1
                dest_loc = l_by_id[chain[cj][1]]
                prefix, highlight, _ = self._format_step_text(ptype, dest_loc)
                steps.append(
                    {
                        "prefix": f"{step_num}. {prefix}",
                        "highlight": highlight,
                        "path_type": ptype,
                        "is_start": False,
                        "is_end": False,
                    }
                )
                step_num += 1
                ci = cj + 1
                continue

            if ptype in (PATH_OUTSIDE, PATH_BRIEFLY_OUTSIDE):
                has_full_outside = ptype == PATH_OUTSIDE
                cj = ci
                while cj + 1 < len(chain) and chain[cj + 1][2]["path_type"] in (
                    PATH_OUTSIDE,
                    PATH_BRIEFLY_OUTSIDE,
                ):
                    cj += 1
                    if chain[cj][2]["path_type"] == PATH_OUTSIDE:
                        has_full_outside = True
                dest_loc = l_by_id[chain[cj][1]]
                eff_type = PATH_OUTSIDE if has_full_outside else PATH_BRIEFLY_OUTSIDE
                prefix, highlight, _ = self._format_step_text(eff_type, dest_loc)
                steps.append(
                    {
                        "prefix": f"{step_num}. {prefix}",
                        "highlight": highlight,
                        "path_type": eff_type,
                        "is_start": False,
                        "is_end": False,
                    }
                )
                step_num += 1
                ci = cj + 1
                continue

            if (
                ptype == PATH_INSIDE
                and la.get("building_id") is not None
                and la.get("building_id") == lb.get("building_id")
            ):
                same_bid = la["building_id"]
                cj = ci
                while cj + 1 < len(chain):
                    n_la = l_by_id[chain[cj + 1][0]]
                    n_lb = l_by_id[chain[cj + 1][1]]
                    if (
                        chain[cj + 1][2]["path_type"] == PATH_INSIDE
                        and n_la.get("building_id") == same_bid
                        and n_lb.get("building_id") == same_bid
                    ):
                        cj += 1
                    else:
                        break
                has_adj_stairs = (
                    ci > 0
                    and chain[ci - 1][2]["path_type"] in VERTICAL_PATH_TYPES
                    and l_by_id[chain[ci - 1][1]].get("building_id") == same_bid
                ) or (
                    cj + 1 < len(chain)
                    and chain[cj + 1][2]["path_type"] in VERTICAL_PATH_TYPES
                    and l_by_id[chain[cj + 1][0]].get("building_id") == same_bid
                )
                if same_bid not in (start_bid, end_bid) and not has_adj_stairs:
                    b_mid_name = b_by_id[same_bid]["name"]
                    steps.append(
                        {
                            "prefix": f"{step_num}. Walk through",
                            "highlight": b_mid_name,
                            "path_type": PATH_INSIDE,
                            "is_start": False,
                            "is_end": False,
                        }
                    )
                    step_num += 1
                ci = cj + 1
                continue

            prefix, highlight, _ = self._format_step_text(ptype, lb)
            steps.append(
                {
                    "prefix": f"{step_num}. {prefix}",
                    "highlight": highlight,
                    "path_type": ptype,
                    "is_start": False,
                    "is_end": False,
                }
            )
            step_num += 1
            ci += 1

        if post_segs:
            for ps in post_segs:
                segments.append(ps)
                total_meters += ps["meters"]
                total_seconds += ps["seconds"]
            steps.append(
                {
                    "prefix": f"{step_num}. Walk outside to",
                    "highlight": (end_location or post_segs[-1]["loc_b"])["name"],
                    "path_type": PATH_OUTSIDE,
                    "is_start": False,
                    "is_end": False,
                }
            )

        last_loc = (
            post_segs[-1]["loc_b"]
            if post_segs
            else (l_by_id[chain[-1][1]] if chain else end_location)
        )
        if last_loc is not None:
            steps.append(
                {
                    "prefix": "Arrive at",
                    "highlight": (
                        f"{last_loc['name'].split('-')[0]} {last_loc['room_code']} (floor {last_loc.get('floor', 0)})"
                        if last_loc.get("building_id") and last_loc.get("room_code")
                        else (
                            f"{last_loc['name'].split('-')[0]}(floor {last_loc.get('floor', 0)})"
                            if last_loc.get("building_id")
                            else last_loc["name"]
                        )
                    ),
                    "path_type": None,
                    "is_start": False,
                    "is_end": True,
                }
            )

        return {
            "found": True,
            "start_building": start_building,
            "end_building": end_building,
            "start_location": first_loc or start_location,
            "end_location": last_loc or end_location,
            "weather": weather,
            "total_meters": round(total_meters, 1),
            "total_seconds": round(total_seconds, 1),
            "total_minutes": round(total_seconds / 60.0),
            "stairs_count": stairs_count,
            "bridge_or_tunnel_count": bridge_tunnel_count,
            "segments": segments,
            "steps": steps,
            "route_issues": route_issues,
        }

    def find_route(
        self, start_building: str, end_building: str, weather: str = "snowy"
    ) -> dict[str, Any]:
        with self._lock:
            if weather not in ("snowy", "sunny"):
                raise ValueError("weather must be 'snowy' or 'sunny'")
            b_start = self._resolve_building(start_building)
            b_end = self._resolve_building(end_building)
            if not b_start or not b_end:
                raise ValueError("Start and end buildings are required.")

            b_by_id, l_by_id, _ = self._indexes()
            start_locs = [l for l in self.locations if l.get("building_id") == b_start["id"]]
            end_locs = [l for l in self.locations if l.get("building_id") == b_end["id"]]
            if not start_locs or not end_locs:
                return {
                    "found": False,
                    "start_building": b_start,
                    "end_building": b_end,
                    "weather": weather,
                    "reason": "Missing location for start or end building.",
                }

            # Multi-source / multi-target over all building hubs (zero center-floor stair bias)
            start_hubs = [l for l in start_locs if self._is_building_hub(l, b_by_id)] or start_locs
            end_hubs = [l for l in end_locs if self._is_building_hub(l, b_by_id)] or end_locs
            start_weights = {l["id"]: 0.0 for l in start_hubs}
            goal_weights = {l["id"]: 0.0 for l in end_hubs}

            sid, gid, chain = self._a_star_multi(start_weights, goal_weights, weather)
            if sid is None or gid is None:
                return {
                    "found": False,
                    "start_building": b_start,
                    "end_building": b_end,
                    "weather": weather,
                    "start_location": self._get_location_from_building(b_start),
                    "end_location": self._get_location_from_building(b_end),
                    "segments": [],
                    "steps": [],
                    "route_issues": [
                        {
                            "code": "NO_ROUTE",
                            "severity": "error",
                            "title": f"No route found from {b_start['name']} to {b_end['name']}",
                            "detail": "Graph has no connected path between these buildings.",
                        }
                    ],
                }

            # Strip any accidental leading/trailing STAIRS/ELEVATOR when routing building-to-building
            while chain and chain[0][2]["path_type"] in VERTICAL_PATH_TYPES:
                chain.pop(0)
            while chain and chain[-1][2]["path_type"] in VERTICAL_PATH_TYPES:
                chain.pop()

            return self._build_route_result(
                chain,
                weather,
                start_building=b_start,
                end_building=b_end,
                start_location=l_by_id[sid],
                end_location=l_by_id[gid],
            )

    def find_route_locations(
        self, start_location_id: str, end_location_id: str, weather: str = "snowy"
    ) -> dict[str, Any]:
        """Exact A* route between two specific Location nodes (preserving start/end floor stairs/elevators)."""
        with self._lock:
            if weather not in ("snowy", "sunny"):
                raise ValueError("weather must be 'snowy' or 'sunny'")
            b_by_id, l_by_id, _ = self._indexes()
            if start_location_id not in l_by_id:
                raise ValueError(f"Unknown start_location_id: {start_location_id}")
            if end_location_id not in l_by_id:
                raise ValueError(f"Unknown end_location_id: {end_location_id}")

            loc_s = l_by_id[start_location_id]
            loc_e = l_by_id[end_location_id]
            b_start = b_by_id.get(loc_s.get("building_id") or "") or {
                "id": "__loc_start__",
                "name": loc_s["name"],
                "full_name": loc_s["name"],
            }
            b_end = b_by_id.get(loc_e.get("building_id") or "") or {
                "id": "__loc_end__",
                "name": loc_e["name"],
                "full_name": loc_e["name"],
            }

            if start_location_id == end_location_id:
                return self._build_route_result(
                    [],
                    weather,
                    start_building=b_start,
                    end_building=b_end,
                    start_location=loc_s,
                    end_location=loc_e,
                )

            sid, gid, chain = self._a_star_multi(
                {start_location_id: 0.0}, {end_location_id: 0.0}, weather
            )
            if sid is None or gid is None:
                return {
                    "found": False,
                    "start_building": b_start,
                    "end_building": b_end,
                    "start_location": loc_s,
                    "end_location": loc_e,
                    "weather": weather,
                    "segments": [],
                    "steps": [],
                    "route_issues": [
                        {
                            "code": "NO_ROUTE",
                            "severity": "error",
                            "title": f"No route found from {loc_s['name']} to {loc_e['name']}",
                            "detail": "Graph has no connected path between these locations.",
                        }
                    ],
                }

            return self._build_route_result(
                chain,
                weather,
                start_building=b_start,
                end_building=b_end,
                start_location=loc_s,
                end_location=loc_e,
            )

    def _snap_point_to_graph(
        self,
        lat: float,
        lng: float,
        weather: str,
        b_by_id: dict[str, dict[str, Any]],
        l_by_id: dict[str, dict[str, Any]],
    ) -> dict[str, Any] | None:
        """Snap arbitrary point onto the nearest walkable polyline edge (dynamic edge split)."""
        outdoor_edges = [
            p
            for p in self.paths
            if p.get("path_type") in (PATH_OUTSIDE, PATH_BRIEFLY_OUTSIDE)
            and p["loc_a_id"] in l_by_id
            and p["loc_b_id"] in l_by_id
        ]
        pool = outdoor_edges or [
            p
            for p in self.paths
            if p.get("path_type") not in VERTICAL_PATH_TYPES
            and p["loc_a_id"] in l_by_id
            and p["loc_b_id"] in l_by_id
        ]
        if not pool:
            return None

        best: dict[str, Any] | None = None
        for p in pool:
            la = l_by_id[p["loc_a_id"]]
            lb = l_by_id[p["loc_b_id"]]
            pts = self._path_points(p, la, lb)
            if len(pts) < 2:
                continue
            proj_info = _split_polyline_at_projection(lat, lng, pts)
            if best is None or proj_info["perp_m"] < best["proj"]["perp_m"]:
                best = {"path": p, "la": la, "lb": lb, "pts": pts, "proj": proj_info}

        if best is None:
            return None

        ptype = best["path"]["path_type"]
        edge_mult = _type_multiplier(ptype, weather)
        walk_mult = _type_multiplier(PATH_OUTSIDE, weather)
        perp_cost = best["proj"]["perp_m"] * walk_mult
        weights: dict[str, float] = {
            best["la"]["id"]: perp_cost + best["proj"]["len_a"] * edge_mult,
            best["lb"]["id"]: perp_cost + best["proj"]["len_b"] * edge_mult,
        }
        best["weights"] = weights
        return best

    def _make_virtual_segment(
        self,
        path_id: str,
        path_type: str,
        loc_a: dict[str, Any],
        loc_b: dict[str, Any],
        pts: list[list[float]],
    ) -> dict[str, Any]:
        meters = sum(
            haversine_meters(pts[i][0], pts[i][1], pts[i + 1][0], pts[i + 1][1])
            for i in range(len(pts) - 1)
        )
        straight = haversine_meters(loc_a["lat"], loc_a["lng"], loc_b["lat"], loc_b["lng"])
        return {
            "path_id": path_id,
            "path_type": path_type,
            "reversed": False,
            "loc_a": loc_a,
            "loc_b": loc_b,
            "points": pts,
            "midpoint": self._polyline_midpoint(pts),
            "meters": round(meters, 2),
            "straight_meters": round(straight, 2),
            "seconds": round(meters / WALK_SPEED, 1),
            "dropped_by_formatter": False,
        }

    def find_route_points(
        self,
        start_lat: float,
        start_lng: float,
        end_lat: float,
        end_lng: float,
        weather: str = "snowy",
    ) -> dict[str, Any]:
        """Point-to-point A* from arbitrary coordinates (start_lat, start_lng) to (end_lat, end_lng) with dynamic edge-snapping."""
        with self._lock:
            if weather not in ("snowy", "sunny"):
                raise ValueError("weather must be 'snowy' or 'sunny'")
            b_by_id, l_by_id, _ = self._indexes()

            slat, slng = float(start_lat), float(start_lng)
            elat, elng = float(end_lat), float(end_lng)
            start_pt_loc = {
                "id": "pt-start",
                "name": "Start Point",
                "lat": round(slat, 7),
                "lng": round(slng, 7),
                "floor": 1,
                "building_id": None,
            }
            end_pt_loc = {
                "id": "pt-end",
                "name": "Destination",
                "lat": round(elat, 7),
                "lng": round(elng, 7),
                "floor": 1,
                "building_id": None,
            }
            pseudo_start = {"id": "__pt_start__", "name": "Start Point", "full_name": "Start Point"}
            pseudo_end = {"id": "__pt_end__", "name": "Destination", "full_name": "Destination"}

            snap_s = self._snap_point_to_graph(slat, slng, weather, b_by_id, l_by_id)
            snap_e = self._snap_point_to_graph(elat, elng, weather, b_by_id, l_by_id)
            if snap_s is None or snap_e is None:
                return {"found": False, "weather": weather, "segments": [], "steps": [], "route_issues": []}

            proj_s_pt = snap_s["proj"]["proj"]
            proj_e_pt = snap_e["proj"]["proj"]
            proj_s_loc = {
                "id": "pt-snap-start",
                "name": "Footpath",
                "lat": proj_s_pt[0],
                "lng": proj_s_pt[1],
                "floor": 1,
                "building_id": None,
            }
            proj_e_loc = {
                "id": "pt-snap-end",
                "name": "Footpath",
                "lat": proj_e_pt[0],
                "lng": proj_e_pt[1],
                "floor": 1,
                "building_id": None,
            }

            # Same-edge direct walk check
            if snap_s["path"]["id"] == snap_e["path"]["id"]:
                sub_pts = _sub_polyline(snap_s["pts"], snap_s["proj"], snap_e["proj"])
                direct_segs: list[dict[str, Any]] = []
                if snap_s["proj"]["perp_m"] >= 1.5:
                    direct_segs.append(
                        self._make_virtual_segment(
                            "snap-start-perp",
                            PATH_OUTSIDE,
                            start_pt_loc,
                            proj_s_loc,
                            [[start_pt_loc["lat"], start_pt_loc["lng"]], proj_s_pt],
                        )
                    )
                if len(sub_pts) >= 2:
                    direct_segs.append(
                        self._make_virtual_segment(
                            "snap-same-edge",
                            snap_s["path"]["path_type"],
                            proj_s_loc,
                            proj_e_loc,
                            sub_pts,
                        )
                    )
                if snap_e["proj"]["perp_m"] >= 1.5:
                    direct_segs.append(
                        self._make_virtual_segment(
                            "snap-end-perp",
                            PATH_OUTSIDE,
                            proj_e_loc,
                            end_pt_loc,
                            [proj_e_pt, [end_pt_loc["lat"], end_pt_loc["lng"]]],
                        )
                    )
                return self._build_route_result(
                    [],
                    weather,
                    start_building=pseudo_start,
                    end_building=pseudo_end,
                    start_location=start_pt_loc,
                    end_location=end_pt_loc,
                    prepend_segments=direct_segs,
                )

            sid, gid, chain = self._a_star_multi(snap_s["weights"], snap_e["weights"], weather)
            if sid is None or gid is None:
                return {"found": False, "weather": weather, "segments": [], "steps": [], "route_issues": []}

            loc_s = l_by_id[sid]
            loc_g = l_by_id[gid]

            pre_segs: list[dict[str, Any]] = []
            if snap_s["proj"]["perp_m"] >= 1.5:
                pre_segs.append(
                    self._make_virtual_segment(
                        "snap-start-perp",
                        PATH_OUTSIDE,
                        start_pt_loc,
                        proj_s_loc,
                        [[start_pt_loc["lat"], start_pt_loc["lng"]], proj_s_pt],
                    )
                )
            pts_to_s = (
                snap_s["proj"]["to_a"]
                if sid == snap_s["la"]["id"]
                else snap_s["proj"]["to_b"]
            )
            if len(pts_to_s) >= 2:
                pre_segs.append(
                    self._make_virtual_segment(
                        "snap-start-edge",
                        snap_s["path"]["path_type"],
                        proj_s_loc if snap_s["proj"]["perp_m"] >= 1.5 else start_pt_loc,
                        loc_s,
                        pts_to_s,
                    )
                )

            post_segs: list[dict[str, Any]] = []
            pts_from_g = list(
                reversed(
                    snap_e["proj"]["to_a"]
                    if gid == snap_e["la"]["id"]
                    else snap_e["proj"]["to_b"]
                )
            )
            if len(pts_from_g) >= 2:
                post_segs.append(
                    self._make_virtual_segment(
                        "snap-end-edge",
                        snap_e["path"]["path_type"],
                        loc_g,
                        proj_e_loc if snap_e["proj"]["perp_m"] >= 1.5 else end_pt_loc,
                        pts_from_g,
                    )
                )
            if snap_e["proj"]["perp_m"] >= 1.5:
                post_segs.append(
                    self._make_virtual_segment(
                        "snap-end-perp",
                        PATH_OUTSIDE,
                        proj_e_loc,
                        end_pt_loc,
                        [proj_e_pt, [end_pt_loc["lat"], end_pt_loc["lng"]]],
                    )
                )

            return self._build_route_result(
                chain,
                weather,
                start_building=pseudo_start,
                end_building=pseudo_end,
                start_location=start_pt_loc,
                end_location=end_pt_loc,
                prepend_segments=pre_segs,
                append_segments=post_segs,
            )

    def run_diagnostics(
        self,
        severity: str | None = None,
        code: str | None = None,
        limit: int = 300,
    ) -> dict[str, Any]:
        with self._lock:
            b_by_id, l_by_id, _ = self._indexes()
            issues: list[dict[str, Any]] = []

            def add_issue(
                sev: str,
                issue_code: str,
                title: str,
                detail: str,
                entity_type: str,
                entity_id: str,
                focus_latlng: list[float] | None = None,
            ) -> None:
                issues.append(
                    {
                        "id": f"{issue_code}:{entity_id}",
                        "severity": sev,
                        "code": issue_code,
                        "title": title,
                        "detail": detail,
                        "entity_type": entity_type,
                        "entity_id": entity_id,
                        "focus_latlng": focus_latlng,
                    }
                )

            # 1. Building main floor existence & connectivity
            adj_locs: dict[str, list[str]] = defaultdict(list)
            for p in self.paths:
                if p["loc_a_id"] in l_by_id and p["loc_b_id"] in l_by_id:
                    adj_locs[p["loc_a_id"]].append(p["loc_b_id"])
                    adj_locs[p["loc_b_id"]].append(p["loc_a_id"])

            for b in self.buildings:
                locs = [loc for loc in self.locations if loc.get("building_id") == b["id"]]
                if not locs:
                    add_issue(
                        "error",
                        "MISSING_MAIN_FLOOR",
                        f"{b['name']} has no locations",
                        f"Building {b['name']} ({b['full_name']}) cannot be routed to/from.",
                        "building",
                        b["id"],
                        [b["lat"], b["lng"]],
                    )
                elif not any(int(l.get("floor", 0)) == int(b.get("main_floor", 1)) for l in locs):
                    add_issue(
                        "warning",
                        "MISSING_MAIN_FLOOR",
                        f"{b['name']} lacks main_floor={b['main_floor']} location",
                        "find_route falls back to an arbitrary floor location.",
                        "building",
                        b["id"],
                        [b["lat"], b["lng"]],
                    )

            # Connected component from largest component (MC or first connected)
            if self.buildings:
                mc = next((b for b in self.buildings if b["name"] == "MC"), self.buildings[0])
                root_loc = self._get_location_from_building(mc)
                reachable: set[str] = set()
                if root_loc:
                    q: deque[str] = deque([root_loc["id"]])
                    reachable.add(root_loc["id"])
                    while q:
                        cur = q.popleft()
                        for nxt in adj_locs.get(cur, ()):
                            if nxt not in reachable:
                                reachable.add(nxt)
                                q.append(nxt)
                    for b in self.buildings:
                        bl = self._get_location_from_building(b)
                        if bl and bl["id"] not in reachable:
                            add_issue(
                                "error",
                                "UNREACHABLE_BUILDING",
                                f"{b['name']} is disconnected from main campus graph",
                                f"No path reaches {b['name']} from {mc['name']}.",
                                "building",
                                b["id"],
                                [b["lat"], b["lng"]],
                            )

            # 2. Path integrity, duplicate edges, hub-spanning bridges/tunnels, geometry mismatch
            seen_edges: dict[tuple[str, str, str], list[dict[str, Any]]] = defaultdict(list)
            indoor_adj: dict[str, set[str]] = defaultdict(set)

            for p in self.paths:
                pid = p["id"]
                la = l_by_id.get(p["loc_a_id"])
                lb = l_by_id.get(p["loc_b_id"])
                ptype = p.get("path_type", "")

                if ptype not in PATH_TYPES:
                    add_issue(
                        "error",
                        "INVALID_PATH_TYPE",
                        f"Invalid path_type '{ptype}'",
                        f"Path {pid} has unsupported path_type.",
                        "path",
                        pid,
                        [la["lat"], la["lng"]] if la else None,
                    )

                if not la or not lb:
                    add_issue(
                        "error",
                        "BROKEN_REF",
                        f"Path {pid[:8]} references missing location",
                        f"loc_a_id={p['loc_a_id']}, loc_b_id={p['loc_b_id']}.",
                        "path",
                        pid,
                        None,
                    )
                    continue

                if p["loc_a_id"] == p["loc_b_id"]:
                    add_issue(
                        "error",
                        "SELF_LOOP",
                        f"Self-loop on {la['name']}",
                        f"Path {pid} connects {la['name']} to itself.",
                        "path",
                        pid,
                        [la["lat"], la["lng"]],
                    )

                pair = tuple(sorted([la["id"], lb["id"]]))
                seen_edges[(pair[0], pair[1], ptype)].append(p)

                pts = self._path_points(p, la, lb)
                mid = self._polyline_midpoint(pts) if pts else [la["lat"], la["lng"]]
                meters = self._path_meters(p, la, lb)
                straight = haversine_meters(la["lat"], la["lng"], lb["lat"], lb["lng"])

                if ptype not in (*VERTICAL_PATH_TYPES, PATH_OUTSIDE):
                    indoor_adj[la["id"]].add(lb["id"])
                    indoor_adj[lb["id"]].add(la["id"])

                if ptype in VERTICAL_PATH_TYPES and int(la.get("floor", 0)) == int(lb.get("floor", 0)):
                    add_issue(
                        "warning",
                        "VERTICAL_SAME_FLOOR",
                        f"{ptype} connects same floor F{la.get('floor', 0)} ({la['name']} ↔ {lb['name']})",
                        "Vertical connectors should connect different floors.",
                        "path",
                        pid,
                        [la["lat"], la["lng"]],
                    )

                if ptype in (PATH_BRIDGE, PATH_TUNNEL):
                    a_hub = self._is_building_hub(la, b_by_id)
                    b_hub = self._is_building_hub(lb, b_by_id)
                    if a_hub or b_hub:
                        add_issue(
                            "warning",
                            "BRIDGE_OR_TUNNEL_FROM_HUB",
                            f"{ptype}: {la['name']} ↔ {lb['name']} starts at hub",
                            "Split into INSIDE segments inside buildings + BRIDGE/TUNNEL only between building edges.",
                            "path",
                            pid,
                            mid,
                        )
                    if 0 < meters < 5.0:
                        add_issue(
                            "info",
                            "BADGE_BELOW_THRESHOLD",
                            f"{ptype} {la['name']} ↔ {lb['name']} is {meters:.1f}m (<5m)",
                            "Bridge/tunnel segment is shorter than 5m.",
                            "path",
                            pid,
                            mid,
                        )

                if ptype not in VERTICAL_PATH_TYPES and (la.get("building_id") is None or lb.get("building_id") is None):
                    is_jct = la["name"].startswith(("TUNNEL_JCT_", "BRIDGE_JCT_")) or lb["name"].startswith(
                        ("TUNNEL_JCT_", "BRIDGE_JCT_")
                    )
                    if ptype != PATH_OUTSIDE and not is_jct:
                        add_issue(
                            "info",
                            "NULL_NODE_NON_OUTSIDE",
                            f"{ptype} connects to null-building node ({la['name']} ↔ {lb['name']})",
                            "format_string.dart drops steps whose destination has building_id == null.",
                            "path",
                            pid,
                            mid,
                        )

                wps = self._path_waypoints(p)
                if ptype not in VERTICAL_PATH_TYPES and meters > 80.0 and len(wps) == 0:
                    add_issue(
                        "info",
                        "MISSING_WAYPOINTS",
                        f"Long straight {ptype} ({meters:.0f}m): {la['name']} ↔ {lb['name']}",
                        "No intermediate waypoints; line cuts straight across map.",
                        "path",
                        pid,
                        mid,
                    )

            for (_, _, ptype), dup_list in seen_edges.items():
                if len(dup_list) > 1:
                    first = dup_list[0]
                    la = l_by_id[first["loc_a_id"]]
                    lb = l_by_id[first["loc_b_id"]]
                    add_issue(
                        "warning",
                        "DUPLICATE_EDGE",
                        f"{len(dup_list)}x duplicate {ptype}: {la['name']} ↔ {lb['name']}",
                        "Graph is undirected in A*; redundant edges inflate paths.json.",
                        "path",
                        first["id"],
                        [la["lat"], la["lng"]],
                    )

            # 3. Indoor node connectivity & floorplan bounds check
            fp_by_bldg_floor = {
                (fp["building_id"], int(fp["floor"])): fp for fp in self.floor_plans
            }
            if self.buildings:
                for loc in self.locations:
                    kind = loc.get("kind")
                    if kind in ("corridor", "room", "stairs", "elevator", "entrance", "portal", "washroom"):
                        if root_loc and loc["id"] not in reachable:
                            add_issue(
                                "error",
                                "INDOOR_DISCONNECTED_NODE",
                                f"Disconnected indoor {kind}: {loc['name']} (F{loc.get('floor', 0)})",
                                "Indoor node cannot reach main campus graph.",
                                "location",
                                loc["id"],
                                [loc["lat"], loc["lng"]],
                            )
                    if kind is not None and loc.get("building_id"):
                        fp = fp_by_bldg_floor.get((loc["building_id"], int(loc.get("floor", 0))))
                        if fp is not None:
                            bnds = fp["bounds"]
                            pad_deg = 0.00022
                            if (
                                loc["lat"] < bnds["south"] - pad_deg
                                or loc["lat"] > bnds["north"] + pad_deg
                                or loc["lng"] < bnds["west"] - pad_deg
                                or loc["lng"] > bnds["east"] + pad_deg
                            ):
                                add_issue(
                                    "warning",
                                    "INDOOR_NODE_OUTSIDE_FLOORPLAN",
                                    f"{loc['name']} is outside {fp['building_name']} {fp['floor_label']} bounds",
                                    "Node coordinates lie >20m outside calibrated floor plan bounds.",
                                    "location",
                                    loc["id"],
                                    [loc["lat"], loc["lng"]],
                                )

            sev_rank = {"error": 0, "warning": 1, "info": 2}
            issues.sort(key=lambda item: (sev_rank.get(item["severity"], 9), item["code"], item["title"]))

            counts = Counter(i["severity"] for i in issues)
            code_counts = Counter(i["code"] for i in issues)

            filtered = issues
            if severity:
                filtered = [i for i in filtered if i["severity"] == severity]
            if code:
                filtered = [i for i in filtered if i["code"] == code]

            return {
                "total": len(issues),
                "filtered_total": len(filtered),
                "severity_counts": dict(counts),
                "code_counts": dict(sorted(code_counts.items())),
                "issues": filtered[:limit],
            }

    # --- Mutations ---

    def add_location(
        self,
        name: str,
        lat: float,
        lng: float,
        floor: int = 1,
        building: str | None = None,
        location_id: str | None = None,
        kind: str | None = None,
        room_code: str | None = None,
    ) -> dict[str, Any]:
        with self._lock:
            clean_name = name.strip()
            if not clean_name:
                raise ValueError("Location name cannot be empty.")
            lat_f, lng_f = float(lat), float(lng)
            if not (-90.0 <= lat_f <= 90.0 and -180.0 <= lng_f <= 180.0):
                raise ValueError("Invalid lat/lng coordinates.")
            b_obj = self._resolve_building(building)
            lid = location_id.strip() if location_id else str(uuid.uuid4())
            if any(l["id"] == lid for l in self.locations):
                raise ValueError(f"Duplicate location id: {lid}")

            self._push_undo()
            record: dict[str, Any] = {
                "id": lid,
                "name": clean_name,
                "lat": round(lat_f, 7),
                "lng": round(lng_f, 7),
                "floor": int(floor),
                "building_id": b_obj["id"] if b_obj else None,
            }
            if kind is not None and str(kind).strip():
                record["kind"] = str(kind).strip()
            if room_code is not None and str(room_code).strip():
                record["room_code"] = str(room_code).strip()
            self.locations.append(record)
            self._save()
            return copy.deepcopy(record)

    def update_location(
        self,
        location_id: str,
        *,
        name: str | None = None,
        lat: float | None = None,
        lng: float | None = None,
        floor: int | None = None,
        building: str | None = ...,  # type: ignore[assignment]
        kind: str | None = ...,  # type: ignore[assignment]
        room_code: str | None = ...,  # type: ignore[assignment]
    ) -> dict[str, Any]:
        with self._lock:
            idx = next((i for i, l in enumerate(self.locations) if l["id"] == location_id), None)
            if idx is None:
                raise ValueError(f"Unknown location_id: {location_id}")
            cur = copy.deepcopy(self.locations[idx])
            if name is not None:
                clean = name.strip()
                if not clean:
                    raise ValueError("Location name cannot be empty.")
                cur["name"] = clean
            if lat is not None:
                cur["lat"] = round(float(lat), 7)
            if lng is not None:
                cur["lng"] = round(float(lng), 7)
            if floor is not None:
                cur["floor"] = int(floor)
            if building is not ...:
                b_obj = self._resolve_building(building)
                cur["building_id"] = b_obj["id"] if b_obj else None
            if kind is not ...:
                if kind is None or str(kind).strip() == "":
                    cur.pop("kind", None)
                else:
                    cur["kind"] = str(kind).strip()
            if room_code is not ...:
                if room_code is None or str(room_code).strip() == "":
                    cur.pop("room_code", None)
                else:
                    cur["room_code"] = str(room_code).strip()

            self._push_undo()
            self.locations[idx] = cur
            self._save()
            return copy.deepcopy(cur)

    def delete_location(self, location_id: str, cascade_paths: bool = False) -> dict[str, Any]:
        with self._lock:
            idx = next((i for i, l in enumerate(self.locations) if l["id"] == location_id), None)
            if idx is None:
                raise ValueError(f"Unknown location_id: {location_id}")
            attached = [
                p for p in self.paths if p["loc_a_id"] == location_id or p["loc_b_id"] == location_id
            ]
            if attached and not cascade_paths:
                raise ValueError(
                    f"Location {location_id} still has {len(attached)} connected path(s). Pass cascade_paths=True to delete them."
                )
            self._push_undo()
            removed_loc = self.locations.pop(idx)
            removed_paths: list[str] = []
            if attached:
                attached_ids = {p["id"] for p in attached}
                removed_paths = sorted(attached_ids)
                self.paths = [p for p in self.paths if p["id"] not in attached_ids]
            self._save()
            return {"deleted_location": removed_loc, "deleted_path_ids": removed_paths}

    def add_path(
        self,
        loc_a_id: str,
        loc_b_id: str,
        path_type: str,
        waypoints: list[list[float]] | None = None,
        building: str | None = None,
        path_id: str | None = None,
    ) -> dict[str, Any]:
        with self._lock:
            if path_type not in PATH_TYPES:
                raise ValueError(f"Invalid path_type {path_type!r}; expected one of {PATH_TYPES}.")
            if loc_a_id == loc_b_id:
                raise ValueError("loc_a_id and loc_b_id cannot be the same.")
            _, l_by_id, _ = self._indexes()
            if loc_a_id not in l_by_id:
                raise ValueError(f"Unknown loc_a_id: {loc_a_id}")
            if loc_b_id not in l_by_id:
                raise ValueError(f"Unknown loc_b_id: {loc_b_id}")
            b_obj = self._resolve_building(building)
            pid = path_id.strip() if path_id else str(uuid.uuid4())
            if any(p["id"] == pid for p in self.paths):
                raise ValueError(f"Duplicate path id: {pid}")

            route_val: dict[str, Any] | None = None
            if path_type not in VERTICAL_PATH_TYPES and waypoints:
                clean_wps = [[round(float(pt[0]), 7), round(float(pt[1]), 7)] for pt in waypoints]
                if clean_wps:
                    route_val = {"route": clean_wps}

            self._push_undo()
            record = {
                "id": pid,
                "loc_a_id": loc_a_id,
                "loc_b_id": loc_b_id,
                "path_type": path_type,
                "building_id": b_obj["id"] if b_obj else None,
                "route": route_val,
            }
            self.paths.append(record)
            self._save()
            return self.get_path(pid)

    def update_path(
        self,
        path_id: str,
        *,
        path_type: str | None = None,
        waypoints: list[list[float]] | None = ...,  # type: ignore[assignment]
        loc_a_id: str | None = None,
        loc_b_id: str | None = None,
        building: str | None = ...,  # type: ignore[assignment]
    ) -> dict[str, Any]:
        with self._lock:
            idx = next((i for i, p in enumerate(self.paths) if p["id"] == path_id), None)
            if idx is None:
                raise ValueError(f"Unknown path_id: {path_id}")
            _, l_by_id, _ = self._indexes()
            cur = copy.deepcopy(self.paths[idx])

            if path_type is not None:
                if path_type not in PATH_TYPES:
                    raise ValueError(f"Invalid path_type: {path_type!r}")
                cur["path_type"] = path_type
            if loc_a_id is not None:
                if loc_a_id not in l_by_id:
                    raise ValueError(f"Unknown loc_a_id: {loc_a_id}")
                cur["loc_a_id"] = loc_a_id
            if loc_b_id is not None:
                if loc_b_id not in l_by_id:
                    raise ValueError(f"Unknown loc_b_id: {loc_b_id}")
                cur["loc_b_id"] = loc_b_id
            if cur["loc_a_id"] == cur["loc_b_id"]:
                raise ValueError("loc_a_id and loc_b_id cannot be equal.")
            if building is not ...:
                b_obj = self._resolve_building(building)
                cur["building_id"] = b_obj["id"] if b_obj else None
            if waypoints is not ...:
                if cur["path_type"] in VERTICAL_PATH_TYPES or not waypoints:
                    cur["route"] = None
                else:
                    clean_wps = [
                        [round(float(pt[0]), 7), round(float(pt[1]), 7)] for pt in waypoints
                    ]
                    cur["route"] = {"route": clean_wps} if clean_wps else None

            self._push_undo()
            self.paths[idx] = cur
            self._save()
            return self.get_path(path_id)

    def delete_path(self, path_id: str) -> dict[str, Any]:
        with self._lock:
            idx = next((i for i, p in enumerate(self.paths) if p["id"] == path_id), None)
            if idx is None:
                raise ValueError(f"Unknown path_id: {path_id}")
            self._push_undo()
            removed = self.paths.pop(idx)
            self._save()
            return {"deleted_path": removed}

    def split_path(
        self,
        path_id: str,
        split_points: list[list[float]],
        segment_types: list[str],
        portal_names: list[str] | None = None,
        portal_buildings: list[str | None] | None = None,
        portal_floors: list[int] | None = None,
    ) -> dict[str, Any]:
        """Split a path at 1 or 2 coordinates into new portal locations and sub-paths."""
        with self._lock:
            idx = next((i for i, p in enumerate(self.paths) if p["id"] == path_id), None)
            if idx is None:
                raise ValueError(f"Unknown path_id: {path_id}")
            orig = self.paths[idx]
            if orig["path_type"] in VERTICAL_PATH_TYPES:
                raise ValueError("Cannot split a STAIRS/ELEVATOR path.")
            if not split_points or len(split_points) > 2:
                raise ValueError("split_points must contain 1 or 2 [lat, lng] coordinates.")
            if len(segment_types) != len(split_points) + 1:
                raise ValueError(
                    f"segment_types must have length {len(split_points) + 1} (got {len(segment_types)})."
                )
            for st in segment_types:
                if st not in PATH_TYPES or st in VERTICAL_PATH_TYPES:
                    raise ValueError(f"Invalid split segment_type: {st!r}")

            b_by_id, l_by_id, _ = self._indexes()
            loc_a = l_by_id[orig["loc_a_id"]]
            loc_b = l_by_id[orig["loc_b_id"]]

            full_poly: list[tuple[float, float]] = [
                (loc_a["lat"], loc_a["lng"]),
                *[(float(w[0]), float(w[1])) for w in self._path_waypoints(orig)],
                (loc_b["lat"], loc_b["lng"]),
            ]

            # Order split points along A -> B using arc projection
            raw_splits: list[tuple[float, int, float, float]] = []
            for s_idx, sp in enumerate(split_points):
                lat_f, lng_f = float(sp[0]), float(sp[1])
                arc, _, _ = _project_point_onto_polyline((lat_f, lng_f), full_poly)
                raw_splits.append((arc, s_idx, lat_f, lng_f))
            raw_splits.sort(key=lambda item: item[0])

            # Project existing interior waypoints along the same arc
            wp_entries: list[tuple[float, list[float]]] = []
            for w in self._path_waypoints(orig):
                arc_w, _, _ = _project_point_onto_polyline((float(w[0]), float(w[1])), full_poly)
                # Drop waypoints that coincide (< 0.8m) with a split point
                if any(haversine_meters(w[0], w[1], sp[2], sp[3]) < 0.8 for sp in raw_splits):
                    continue
                wp_entries.append((arc_w, [round(float(w[0]), 7), round(float(w[1]), 7)]))

            self._push_undo()
            created_locations: list[dict[str, Any]] = []
            for order_i, (_, orig_i, lat_f, lng_f) in enumerate(raw_splits):
                # Infer building and floor cleanly if caller omitted them
                if portal_buildings is not None and orig_i < len(portal_buildings):
                    b_ref = portal_buildings[orig_i]
                    b_obj = self._resolve_building(b_ref) if b_ref else None
                else:
                    if len(raw_splits) == 2:
                        bid = loc_a.get("building_id") if order_i == 0 else loc_b.get("building_id")
                    else:
                        bid = loc_a.get("building_id") or loc_b.get("building_id")
                    b_obj = b_by_id.get(bid) if bid else None

                if portal_floors is not None and orig_i < len(portal_floors):
                    floor_val = int(portal_floors[orig_i])
                else:
                    floor_val = int(
                        loc_a.get("floor", 1) if order_i == 0 else loc_b.get("floor", 1)
                    )

                if portal_names is not None and orig_i < len(portal_names) and portal_names[orig_i].strip():
                    p_name = portal_names[orig_i].strip()
                else:
                    prefix = b_obj["name"] if b_obj else loc_a["name"].split("-")[0]
                    suffix = str(uuid.uuid4())[:4].upper()
                    p_name = f"{prefix}-F{floor_val}-P{suffix}"

                new_loc = {
                    "id": str(uuid.uuid4()),
                    "name": p_name,
                    "lat": round(lat_f, 7),
                    "lng": round(lng_f, 7),
                    "floor": floor_val,
                    "building_id": b_obj["id"] if b_obj else None,
                }
                self.locations.append(new_loc)
                created_locations.append(new_loc)

            chain_nodes = [loc_a, *created_locations, loc_b]
            cut_arcs = [0.0, *[sp[0] for sp in raw_splits], float("inf")]

            created_paths: list[dict[str, Any]] = []
            for seg_i in range(len(segment_types)):
                n_a = chain_nodes[seg_i]
                n_b = chain_nodes[seg_i + 1]
                lo_arc = cut_arcs[seg_i]
                hi_arc = cut_arcs[seg_i + 1]
                seg_wps = [
                    pt for (arc_w, pt) in wp_entries if lo_arc < arc_w < hi_arc
                ]
                new_path = {
                    "id": str(uuid.uuid4()),
                    "loc_a_id": n_a["id"],
                    "loc_b_id": n_b["id"],
                    "path_type": segment_types[seg_i],
                    "building_id": None,
                    "route": {"route": seg_wps} if seg_wps else None,
                }
                self.paths.append(new_path)
                created_paths.append(new_path)

            self.paths = [p for p in self.paths if p["id"] != path_id]
            self._save()

            return {
                "deleted_path_id": path_id,
                "created_locations": copy.deepcopy(created_locations),
                "created_paths": [self.get_path(p["id"]) for p in created_paths],
            }

    def deduplicate_paths(
        self, path_type: str | None = PATH_STAIRS, dry_run: bool = True
    ) -> dict[str, Any]:
        with self._lock:
            seen: dict[tuple[str, str, str], dict[str, Any]] = {}
            duplicates: list[dict[str, Any]] = []
            for p in self.paths:
                if path_type and p["path_type"] != path_type:
                    continue
                pair = tuple(sorted([p["loc_a_id"], p["loc_b_id"]]))
                key = (pair[0], pair[1], p["path_type"])
                if key in seen:
                    duplicates.append(p)
                else:
                    seen[key] = p

            removed_ids = [d["id"] for d in duplicates]
            if not dry_run and removed_ids:
                self._push_undo()
                remove_set = set(removed_ids)
                self.paths = [p for p in self.paths if p["id"] not in remove_set]
                self._save()

            return {
                "dry_run": dry_run,
                "path_type_filter": path_type,
                "duplicate_count": len(removed_ids),
                "removed_path_ids": removed_ids,
            }

    def delete_building(self, building_ref: str, cascade: bool = True) -> dict[str, Any]:
        """Delete a building (and optionally all its locations and attached paths)."""
        with self._lock:
            target = self._resolve_building(building_ref)
            if target is None:
                raise ValueError("building_ref is required.")
            bid = target["id"]
            locs = [l for l in self.locations if l.get("building_id") == bid]
            loc_ids = {l["id"] for l in locs}
            attached_paths = [
                p
                for p in self.paths
                if p.get("building_id") == bid
                or p["loc_a_id"] in loc_ids
                or p["loc_b_id"] in loc_ids
            ]
            if (locs or attached_paths) and not cascade:
                raise ValueError(
                    f"Building {target['name']} still has {len(locs)} location(s) and {len(attached_paths)} path(s). Pass cascade=True."
                )

            self._push_undo()
            self.buildings = [b for b in self.buildings if b["id"] != bid]
            if cascade:
                self.locations = [l for l in self.locations if l["id"] not in loc_ids]
                attached_ids = {p["id"] for p in attached_paths}
                self.paths = [p for p in self.paths if p["id"] not in attached_ids]
            self._save()
            return {
                "deleted_building": target,
                "deleted_location_ids": sorted(loc_ids),
                "deleted_path_ids": sorted(p["id"] for p in attached_paths),
            }

    # --- Floor Plans & Indoor Graph Tools ---

    def list_floor_plans(self, building: str | None = None) -> list[dict[str, Any]]:
        with self._lock:
            if building is not None and building.strip() != "":
                b_obj = self._resolve_building(building)
                bid = b_obj["id"] if b_obj else None
                return [copy.deepcopy(fp) for fp in self.floor_plans if fp["building_id"] == bid]
            return copy.deepcopy(self.floor_plans)

    def upsert_floor_plan(
        self,
        building: str,
        floor: int,
        floor_label: str,
        image_asset: str,
        image_width: int,
        image_height: int,
        top_left: list[float],
        bottom_left: list[float],
        bottom_right: list[float],
        plan_id: str | None = None,
    ) -> dict[str, Any]:
        with self._lock:
            b_obj = self._resolve_building(building)
            if not b_obj:
                raise ValueError("Building is required.")
            floor_i = int(floor)
            tl = [round(float(top_left[0]), 7), round(float(top_left[1]), 7)]
            bl = [round(float(bottom_left[0]), 7), round(float(bottom_left[1]), 7)]
            br = [round(float(bottom_right[0]), 7), round(float(bottom_right[1]), 7)]
            pid = (plan_id or f"{b_obj['name']}-F{floor_i}").strip()
            record = {
                "id": pid,
                "building_id": b_obj["id"],
                "building_name": b_obj["name"],
                "floor": floor_i,
                "floor_label": floor_label.strip() or f"{floor_i}F",
                "image_asset": image_asset.strip(),
                "image_width": int(image_width),
                "image_height": int(image_height),
                "corners": {
                    "top_left": tl,
                    "bottom_left": bl,
                    "bottom_right": br,
                },
                "bounds": compute_floor_plan_bounds(tl, bl, br),
            }
            self._push_undo()
            idx = next(
                (
                    i
                    for i, fp in enumerate(self.floor_plans)
                    if fp["id"] == pid
                    or (fp["building_id"] == b_obj["id"] and int(fp["floor"]) == floor_i)
                ),
                None,
            )
            if idx is not None:
                self.floor_plans[idx] = record
            else:
                self.floor_plans.append(record)
            self._save()
            return copy.deepcopy(record)

    def delete_floor_plan(self, plan_id: str) -> dict[str, Any]:
        with self._lock:
            idx = next((i for i, fp in enumerate(self.floor_plans) if fp["id"] == plan_id), None)
            if idx is None:
                raise ValueError(f"Unknown floor plan id: {plan_id}")
            self._push_undo()
            removed = self.floor_plans.pop(idx)
            self._save()
            return {"deleted_floor_plan": removed}

    def convert_pixel_to_latlng(
        self, building: str, floor: int, points: list[list[float]]
    ) -> list[list[float]]:
        with self._lock:
            b_obj = self._resolve_building(building)
            if not b_obj:
                raise ValueError("Building is required.")
            fp = next(
                (
                    f
                    for f in self.floor_plans
                    if f["building_id"] == b_obj["id"] and int(f["floor"]) == int(floor)
                ),
                None,
            )
            if fp is None:
                raise ValueError(f"No calibrated floor plan for {b_obj['name']} floor {floor}.")
            return [pixel_to_latlng(fp, float(pt[0]), float(pt[1])) for pt in points]

    def inspect_building_connections(self, building: str) -> dict[str, Any]:
        with self._lock:
            b_obj = self._resolve_building(building)
            if not b_obj:
                raise ValueError("Building is required.")
            b_by_id, l_by_id, _ = self._indexes()
            bid = b_obj["id"]
            b_locs = [l for l in self.locations if l.get("building_id") == bid]
            b_loc_ids = {l["id"] for l in b_locs}
            fps = [fp for fp in self.floor_plans if fp["building_id"] == bid]

            external_paths: list[dict[str, Any]] = []
            internal_paths: list[dict[str, Any]] = []
            for p in self.paths:
                in_a = p["loc_a_id"] in b_loc_ids
                in_b = p["loc_b_id"] in b_loc_ids
                if not in_a and not in_b and p.get("building_id") != bid:
                    continue
                la = l_by_id.get(p["loc_a_id"])
                lb = l_by_id.get(p["loc_b_id"])
                info = {
                    "id": p["id"],
                    "path_type": p["path_type"],
                    "building_id": p.get("building_id"),
                    "loc_a_id": p["loc_a_id"],
                    "loc_b_id": p["loc_b_id"],
                    "loc_a_name": la["name"] if la else None,
                    "loc_b_name": lb["name"] if lb else None,
                    "loc_a_floor": la.get("floor") if la else None,
                    "loc_b_floor": lb.get("floor") if lb else None,
                    "loc_a_building": b_by_id[la["building_id"]]["name"]
                    if la and la.get("building_id") in b_by_id
                    else None,
                    "loc_b_building": b_by_id[lb["building_id"]]["name"]
                    if lb and lb.get("building_id") in b_by_id
                    else None,
                    "waypoints": self._path_waypoints(p),
                    "meters": round(self._path_meters(p, la, lb), 2) if (la and lb) else 0.0,
                }
                if in_a and in_b:
                    internal_paths.append(info)
                else:
                    external_paths.append(info)

            return {
                "building": copy.deepcopy(b_obj),
                "floor_plans": copy.deepcopy(fps),
                "locations": copy.deepcopy(b_locs),
                "external_paths": external_paths,
                "internal_paths": internal_paths,
            }

    def bulk_upsert_indoor_graph(
        self,
        building: str,
        locations: list[dict[str, Any]] | None = None,
        paths: list[dict[str, Any]] | None = None,
        remove_location_ids: list[str] | None = None,
        remove_path_ids: list[str] | None = None,
        auto_snap_rooms: bool = True,
    ) -> dict[str, Any]:
        """Atomically create/update indoor locations (by lat/lng or pixel px/py) and paths for a building."""
        with self._lock:
            b_obj = self._resolve_building(building)
            if not b_obj:
                raise ValueError("Building is required.")
            bid = b_obj["id"]
            fp_by_floor = {
                int(fp["floor"]): fp for fp in self.floor_plans if fp["building_id"] == bid
            }

            self._push_undo()
            try:
                loc_by_id = {l["id"]: l for l in self.locations}
                loc_by_b_name = {
                    l["name"]: l for l in self.locations if l.get("building_id") == bid
                }
                loc_by_any_name = {l["name"]: l for l in self.locations}
                alias_map: dict[str, str] = {}

                # 1. Removals first (so replacement edges/nodes are clean)
                removed_path_set = set(remove_path_ids or ())
                removed_loc_set = set(remove_location_ids or ())
                if removed_loc_set:
                    self.locations = [l for l in self.locations if l["id"] not in removed_loc_set]
                    self.paths = [
                        p
                        for p in self.paths
                        if p["loc_a_id"] not in removed_loc_set
                        and p["loc_b_id"] not in removed_loc_set
                    ]
                if removed_path_set:
                    self.paths = [p for p in self.paths if p["id"] not in removed_path_set]

                loc_by_id = {l["id"]: l for l in self.locations}
                loc_by_b_name = {
                    l["name"]: l for l in self.locations if l.get("building_id") == bid
                }
                loc_by_any_name = {l["name"]: l for l in self.locations}

                created_locs: list[dict[str, Any]] = []
                updated_locs: list[dict[str, Any]] = []
                touched_room_ids: list[str] = []

                # 2. Upsert locations
                for item in locations or ():
                    floor_i = int(item.get("floor", 1))
                    if "px" in item and "py" in item:
                        fp = fp_by_floor.get(floor_i)
                        if fp is None:
                            raise ValueError(
                                f"Cannot convert px/py on {b_obj['name']} floor {floor_i}: no FloorPlan calibrated."
                            )
                        lat_v, lng_v = pixel_to_latlng(fp, float(item["px"]), float(item["py"]))
                    elif "lat" in item and "lng" in item:
                        lat_v = round(float(item["lat"]), 7)
                        lng_v = round(float(item["lng"]), 7)
                    else:
                        lat_v = lng_v = None

                    req_id = item.get("id")
                    req_name = str(item.get("name", "")).strip()
                    existing = (
                        loc_by_id.get(req_id)
                        if req_id
                        else (loc_by_b_name.get(req_name) if req_name else None)
                    )

                    if existing is not None:
                        if req_name:
                            existing["name"] = req_name
                        if lat_v is not None and lng_v is not None:
                            existing["lat"] = lat_v
                            existing["lng"] = lng_v
                        if "floor" in item:
                            existing["floor"] = floor_i
                        if "kind" in item and item["kind"]:
                            existing["kind"] = str(item["kind"]).strip()
                        if "room_code" in item and item["room_code"]:
                            existing["room_code"] = str(item["room_code"]).strip()
                        rec = existing
                        updated_locs.append(copy.deepcopy(rec))
                    else:
                        if not req_name:
                            raise ValueError("New location requires a non-empty 'name'.")
                        if lat_v is None or lng_v is None:
                            raise ValueError(
                                f"New location '{req_name}' requires either (lat, lng) or (px, py)."
                            )
                        lid = req_id or str(uuid.uuid4())
                        rec = {
                            "id": lid,
                            "name": req_name,
                            "lat": lat_v,
                            "lng": lng_v,
                            "floor": floor_i,
                            "building_id": bid,
                        }
                        if item.get("kind"):
                            rec["kind"] = str(item["kind"]).strip()
                        if item.get("room_code"):
                            rec["room_code"] = str(item["room_code"]).strip()
                        self.locations.append(rec)
                        loc_by_id[lid] = rec
                        loc_by_b_name[req_name] = rec
                        loc_by_any_name[req_name] = rec
                        created_locs.append(copy.deepcopy(rec))

                    if item.get("temp_id"):
                        alias_map[str(item["temp_id"])] = rec["id"]
                    alias_map[rec["name"]] = rec["id"]
                    if rec.get("kind") in ("room", "washroom"):
                        touched_room_ids.append(rec["id"])

                def resolve_loc_ref(ref: str) -> dict[str, Any]:
                    key = str(ref).strip()
                    target_id = alias_map.get(key, key)
                    if target_id in loc_by_id:
                        return loc_by_id[target_id]
                    if key in loc_by_b_name:
                        return loc_by_b_name[key]
                    if key in loc_by_any_name:
                        return loc_by_any_name[key]
                    raise ValueError(f"Unknown location reference in bulk paths: {ref!r}")

                existing_edge_keys = {
                    (tuple(sorted([p["loc_a_id"], p["loc_b_id"]])), p["path_type"])
                    for p in self.paths
                }
                created_paths: list[dict[str, Any]] = []

                def add_edge_if_new(
                    la: dict[str, Any],
                    lb: dict[str, Any],
                    ptype: str,
                    wps: list[list[float]] | None = None,
                    path_bldg_id: str | None = None,
                ) -> dict[str, Any] | None:
                    if la["id"] == lb["id"]:
                        return None
                    key = (tuple(sorted([la["id"], lb["id"]])), ptype)
                    if key in existing_edge_keys:
                        return None
                    existing_edge_keys.add(key)
                    rec = {
                        "id": str(uuid.uuid4()),
                        "loc_a_id": la["id"],
                        "loc_b_id": lb["id"],
                        "path_type": ptype,
                        "building_id": path_bldg_id,
                        "route": {"route": wps} if (wps and ptype not in VERTICAL_PATH_TYPES) else None,
                    }
                    self.paths.append(rec)
                    created_paths.append(copy.deepcopy(rec))
                    return rec

                # 3. Create requested paths
                for p_item in paths or ():
                    ref_a = p_item.get("loc_a") or p_item.get("loc_a_id")
                    ref_b = p_item.get("loc_b") or p_item.get("loc_b_id")
                    if not ref_a or not ref_b:
                        raise ValueError("Each path requires loc_a and loc_b.")
                    la = resolve_loc_ref(ref_a)
                    lb = resolve_loc_ref(ref_b)
                    ptype = p_item.get("path_type", PATH_INSIDE)
                    if ptype not in PATH_TYPES:
                        raise ValueError(f"Invalid path_type: {ptype!r}")

                    wps: list[list[float]] | None = None
                    if ptype not in VERTICAL_PATH_TYPES:
                        if p_item.get("waypoints_px"):
                            fl = int(p_item.get("floor", la.get("floor", 1)))
                            fp = fp_by_floor.get(fl)
                            if fp is None:
                                raise ValueError(
                                    f"No calibrated FloorPlan on {b_obj['name']} floor {fl} for waypoints_px."
                                )
                            wps = [
                                pixel_to_latlng(fp, float(pt[0]), float(pt[1]))
                                for pt in p_item["waypoints_px"]
                            ]
                        elif p_item.get("waypoints"):
                            wps = [
                                [round(float(pt[0]), 7), round(float(pt[1]), 7)]
                                for pt in p_item["waypoints"]
                            ]

                    p_bid = bid if ptype in VERTICAL_PATH_TYPES else None
                    add_edge_if_new(la, lb, ptype, wps=wps, path_bldg_id=p_bid)

                # 4. Auto-snap unconnected rooms/washrooms to nearest same-floor corridor edge/node
                snapped_rooms: list[str] = []
                if auto_snap_rooms and touched_room_ids:
                    connected_ids = set()
                    for p in self.paths:
                        connected_ids.add(p["loc_a_id"])
                        connected_ids.add(p["loc_b_id"])

                    tap_counter = 1
                    for rid in touched_room_ids:
                        if rid in connected_ids:
                            continue
                        room_loc = loc_by_id.get(rid)
                        if not room_loc:
                            continue
                        fl = int(room_loc.get("floor", 1))
                        # Prefer splitting a same-floor INSIDE corridor path in this building
                        candidate_edges = [
                            p
                            for p in list(self.paths)
                            if p["path_type"] == PATH_INSIDE
                            and p["loc_a_id"] in loc_by_id
                            and p["loc_b_id"] in loc_by_id
                            and loc_by_id[p["loc_a_id"]].get("building_id") == bid
                            and loc_by_id[p["loc_b_id"]].get("building_id") == bid
                            and int(loc_by_id[p["loc_a_id"]].get("floor", 0)) == fl
                            and int(loc_by_id[p["loc_b_id"]].get("floor", 0)) == fl
                            and loc_by_id[p["loc_a_id"]].get("kind") not in ("room", "washroom")
                            and loc_by_id[p["loc_b_id"]].get("kind") not in ("room", "washroom")
                        ]
                        best_proj: dict[str, Any] | None = None
                        for edge in candidate_edges:
                            ea = loc_by_id[edge["loc_a_id"]]
                            eb = loc_by_id[edge["loc_b_id"]]
                            pts = self._path_points(edge, ea, eb)
                            if len(pts) < 2:
                                continue
                            proj_info = _split_polyline_at_projection(
                                room_loc["lat"], room_loc["lng"], pts
                            )
                            if best_proj is None or proj_info["perp_m"] < best_proj["proj"]["perp_m"]:
                                best_proj = {"edge": edge, "ea": ea, "eb": eb, "proj": proj_info}

                        if best_proj is not None:
                            proj_pt = best_proj["proj"]["proj"]
                            ea = best_proj["ea"]
                            eb = best_proj["eb"]
                            d_a = haversine_meters(proj_pt[0], proj_pt[1], ea["lat"], ea["lng"])
                            d_b = haversine_meters(proj_pt[0], proj_pt[1], eb["lat"], eb["lng"])
                            if d_a <= 2.0:
                                add_edge_if_new(room_loc, ea, PATH_INSIDE)
                            elif d_b <= 2.0:
                                add_edge_if_new(room_loc, eb, PATH_INSIDE)
                            else:
                                # Insert clean corridor tap node and split the corridor edge
                                tap_name = f"{b_obj['name']}-F{fl}-TAP{tap_counter}"
                                while tap_name in loc_by_b_name:
                                    tap_counter += 1
                                    tap_name = f"{b_obj['name']}-F{fl}-TAP{tap_counter}"
                                tap_counter += 1
                                tap_loc = {
                                    "id": str(uuid.uuid4()),
                                    "name": tap_name,
                                    "lat": round(proj_pt[0], 7),
                                    "lng": round(proj_pt[1], 7),
                                    "floor": fl,
                                    "building_id": bid,
                                    "kind": "corridor",
                                }
                                self.locations.append(tap_loc)
                                loc_by_id[tap_loc["id"]] = tap_loc
                                loc_by_b_name[tap_name] = tap_loc
                                created_locs.append(copy.deepcopy(tap_loc))

                                orig_edge = best_proj["edge"]
                                self.paths = [p for p in self.paths if p["id"] != orig_edge["id"]]
                                existing_edge_keys.discard(
                                    (tuple(sorted([ea["id"], eb["id"]])), PATH_INSIDE)
                                )
                                wps_a = best_proj["proj"]["to_a"][1:-1]
                                wps_b = best_proj["proj"]["to_b"][1:-1]
                                add_edge_if_new(ea, tap_loc, PATH_INSIDE, wps=list(reversed(wps_a)) or None)
                                add_edge_if_new(tap_loc, eb, PATH_INSIDE, wps=wps_b or None)
                                add_edge_if_new(room_loc, tap_loc, PATH_INSIDE)
                            snapped_rooms.append(room_loc["name"])
                            connected_ids.add(rid)
                            continue

                        # Fallback: nearest same-floor non-room node in this building
                        same_floor_nodes = [
                            l
                            for l in self.locations
                            if l.get("building_id") == bid
                            and int(l.get("floor", 0)) == fl
                            and l["id"] != rid
                            and l.get("kind") not in ("room", "washroom")
                        ]
                        if same_floor_nodes:
                            nearest = min(
                                same_floor_nodes,
                                key=lambda n: haversine_meters(
                                    room_loc["lat"], room_loc["lng"], n["lat"], n["lng"]
                                ),
                            )
                            add_edge_if_new(room_loc, nearest, PATH_INSIDE)
                            snapped_rooms.append(room_loc["name"])
                            connected_ids.add(rid)

                self._save()
                return {
                    "building": b_obj["name"],
                    "created_locations_count": len(created_locs),
                    "updated_locations_count": len(updated_locs),
                    "created_paths_count": len(created_paths),
                    "snapped_rooms_count": len(snapped_rooms),
                    "removed_locations_count": len(removed_loc_set),
                    "removed_paths_count": len(removed_path_set),
                    "created_locations": created_locs,
                    "created_paths": created_paths,
                }
            except Exception:
                # Roll back undo entry on failure
                self._undo_stack.pop()
                raise
