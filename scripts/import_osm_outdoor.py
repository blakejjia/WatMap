#!/usr/bin/env python3
"""Import real OpenStreetMap campus footpaths into WatMap's assets/data/*.json.

Preserves all WatMap buildings, indoor/portal locations, and indoor/bridge/
tunnel/briefly-outside/stairs edges while replacing only the sparse outdoor
(building_id == null) nodes and OUTSIDE edges with a contracted OSM pedestrian
graph.

Usage:
    python scripts/import_osm_outdoor.py
    python scripts/import_osm_outdoor.py --dry-run
    python scripts/import_osm_outdoor.py --no-cache
"""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
import tempfile
import urllib.error
import urllib.parse
import urllib.request
import uuid
from collections import defaultdict, deque
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tools.map_studio.store import (  # noqa: E402
    MapStudioStore,
    PATH_INSIDE,
    PATH_OUTSIDE,
    haversine_meters,
)

NO_OUTDOOR_SNAP_BUILDINGS = {"PAC"}
ENTRANCE_RE = re.compile(r"-F-?\d+-E\d+$")

OVERPASS_MIRRORS = (
    "https://overpass-api.de/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
    "https://maps.mail.ru/osm/tools/overpass/api/interpreter",
)

# Covers all 64 WatMap buildings (43.4658..43.4791, -80.5556..-80.5357) with ~220m margin
CAMPUS_BBOX = (43.4638, -80.5580, 43.4812, -80.5335)  # (south, west, north, east)
CACHE_PATH = Path(tempfile.gettempdir()) / "watmap_osm_cache.json"

WALKABLE_HIGHWAYS = {
    "footway",
    "path",
    "pedestrian",
    "steps",
    "living_street",
    "service",
    "residential",
    "unclassified",
    "cycleway",
}


def fetch_osm_data(use_cache: bool = True) -> dict[str, Any]:
    if use_cache and CACHE_PATH.is_file():
        print(f"Loading cached Overpass data from {CACHE_PATH}")
        return json.loads(CACHE_PATH.read_text(encoding="utf-8"))

    s, w, n, e = CAMPUS_BBOX
    query = f"""
[out:json][timeout:60];
(
  way["highway"~"^(footway|path|pedestrian|steps|living_street|service|residential|unclassified|cycleway)$"]({s},{w},{n},{e});
  way["building"]({s},{w},{n},{e});
  node["entrance"]({s},{w},{n},{e});
);
(._;>;);
out body;
""".strip()

    body = urllib.parse.urlencode({"data": query}).encode("utf-8")
    last_err: Exception | None = None

    for url in OVERPASS_MIRRORS:
        print(f"Querying Overpass API: {url} ...")
        req = urllib.request.Request(
            url,
            data=body,
            headers={
                "Content-Type": "application/x-www-form-urlencoded; charset=utf-8",
                "User-Agent": "WatMap-Studio-OSM-Importer/1.0",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=75) as resp:
                raw = resp.read().decode("utf-8")
            data = json.loads(raw)
            if "elements" not in data:
                raise RuntimeError(f"Unexpected Overpass response keys: {list(data.keys())}")
            CACHE_PATH.write_text(raw, encoding="utf-8")
            print(f"Fetched {len(data['elements'])} OSM elements (cached to {CACHE_PATH})")
            return data
        except Exception as exc:
            print(f"  Mirror failed ({url}): {exc}")
            last_err = exc

    raise RuntimeError(f"All Overpass mirrors failed: {last_err}")


def _is_walkable_outdoor_way(tags: dict[str, Any]) -> bool:
    hw = tags.get("highway")
    if hw not in WALKABLE_HIGHWAYS:
        return False
    if tags.get("access") in {"private", "no"}:
        return False
    if tags.get("foot") in {"no", "private"}:
        return False
    if tags.get("indoor") == "yes":
        return False
    if tags.get("area") == "yes":
        return False
    if hw == "construction" or "construction" in tags:
        return False
    if tags.get("service") in {"parking_aisle", "driveway"}:
        return False
    if tags.get("bridge") == "yes" and tags.get("covered") == "yes":
        return False
    return True


def _point_in_polygon(lat: float, lng: float, ring: list[tuple[float, float]]) -> bool:
    inside = False
    n = len(ring)
    if n < 3:
        return False
    j = n - 1
    for i in range(n):
        yi, xi = ring[i]
        yj, xj = ring[j]
        if ((yi > lat) != (yj > lat)) and (
            lng < (xj - xi) * (lat - yi) / ((yj - yi) or 1e-15) + xi
        ):
            inside = not inside
        j = i
    return inside


def _segment_intersection_t(
    a: tuple[float, float],
    b: tuple[float, float],
    c: tuple[float, float],
    d: tuple[float, float],
) -> float | None:
    """Return t in [0, 1] along segment a->b where it intersects segment c->d."""
    r_x, r_y = b[1] - a[1], b[0] - a[0]
    s_x, s_y = d[1] - c[1], d[0] - c[0]
    denom = r_x * s_y - r_y * s_x
    if abs(denom) < 1e-14:
        return None
    q_px, q_py = c[1] - a[1], c[0] - a[0]
    t = (q_px * s_y - q_py * s_x) / denom
    u = (q_px * r_y - q_py * r_x) / denom
    if 0.02 <= t <= 0.98 and 0.0 <= u <= 1.0:
        return t
    return None


def _perimeter_entrance_point(
    hub_pt: tuple[float, float],
    osm_pt: tuple[float, float],
    containing_rings: list[list[tuple[float, float]]],
) -> tuple[float, float]:
    best_t: float | None = None
    for ring in containing_rings:
        for i in range(len(ring) - 1):
            t = _segment_intersection_t(hub_pt, osm_pt, ring[i], ring[i + 1])
            if t is not None and (best_t is None or t < best_t):
                best_t = t
    if best_t is not None:
        return (
            round(hub_pt[0] + (osm_pt[0] - hub_pt[0]) * best_t, 7),
            round(hub_pt[1] + (osm_pt[1] - hub_pt[1]) * best_t, 7),
        )
    total_d = haversine_meters(hub_pt[0], hub_pt[1], osm_pt[0], osm_pt[1])
    if total_d <= 8.0:
        return (round((hub_pt[0] + osm_pt[0]) * 0.5, 7), round((hub_pt[1] + osm_pt[1]) * 0.5, 7))
    frac = min(0.6, 18.0 / total_d)
    return (
        round(hub_pt[0] + (osm_pt[0] - hub_pt[0]) * frac, 7),
        round(hub_pt[1] + (osm_pt[1] - hub_pt[1]) * frac, 7),
    )


def _segment_inside_building(
    pt_a: tuple[float, float],
    pt_b: tuple[float, float],
    rings: list[list[tuple[float, float]]],
) -> bool:
    if not rings:
        return haversine_meters(pt_a[0], pt_a[1], pt_b[0], pt_b[1]) <= 40.0
    for t in (0.12, 0.2, 0.3, 0.35, 0.45, 0.5, 0.6, 0.65, 0.75, 0.8, 0.88):
        lat = pt_a[0] + (pt_b[0] - pt_a[0]) * t
        lng = pt_a[1] + (pt_b[1] - pt_a[1]) * t
        if not any(_point_in_polygon(lat, lng, ring) for ring in rings):
            return False
    return True


def _polyline_inside_building(
    pts: list[tuple[float, float]],
    rings: list[list[tuple[float, float]]],
) -> bool:
    for i in range(len(pts) - 1):
        if not _segment_inside_building(pts[i], pts[i + 1], rings):
            return False
    return True


def _perp_distance_m(
    pt: tuple[float, float], a: tuple[float, float], b: tuple[float, float]
) -> float:
    ref_lat = (a[0] + b[0]) * 0.5
    m_lat = 111320.0
    m_lng = 111320.0 * math.cos(math.radians(ref_lat))
    ax, ay = a[1] * m_lng, a[0] * m_lat
    bx, by = b[1] * m_lng, b[0] * m_lat
    px, py = pt[1] * m_lng, pt[0] * m_lat
    dx, dy = bx - ax, by - ay
    len_sq = dx * dx + dy * dy
    if len_sq <= 1e-12:
        return math.hypot(px - ax, py - ay)
    t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / len_sq))
    return math.hypot(px - (ax + t * dx), py - (ay + t * dy))


def douglas_peucker(pts: list[tuple[float, float]], epsilon_m: float = 1.5) -> list[tuple[float, float]]:
    if len(pts) <= 2:
        return pts
    a, b = pts[0], pts[-1]
    max_d = -1.0
    max_i = 0
    for i in range(1, len(pts) - 1):
        d = _perp_distance_m(pts[i], a, b)
        if d > max_d:
            max_d = d
            max_i = i
    if max_d > epsilon_m:
        left = douglas_peucker(pts[: max_i + 1], epsilon_m)
        right = douglas_peucker(pts[max_i:], epsilon_m)
        return left[:-1] + right
    return [a, b]


def polyline_length_m(pts: list[tuple[float, float]]) -> float:
    total = 0.0
    for i in range(len(pts) - 1):
        total += haversine_meters(pts[i][0], pts[i][1], pts[i + 1][0], pts[i + 1][1])
    return total


def build_contracted_osm_graph(
    osm_data: dict[str, Any],
    store: MapStudioStore,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], dict[str, Any]]:
    elements = osm_data.get("elements", [])
    osm_nodes: dict[int, tuple[float, float, dict[str, Any]]] = {}
    walk_ways: list[list[int]] = []
    building_polys: list[tuple[list[tuple[float, float]], set[int]]] = []
    entrance_node_ids: set[int] = set()

    for el in elements:
        if el.get("type") == "node":
            nid = int(el["id"])
            tags = el.get("tags") or {}
            osm_nodes[nid] = (float(el["lat"]), float(el["lon"]), tags)
            if "entrance" in tags:
                entrance_node_ids.add(nid)

    for el in elements:
        if el.get("type") != "way":
            continue
        tags = el.get("tags") or {}
        nds = [int(n) for n in el.get("nodes", []) if int(n) in osm_nodes]
        if len(nds) < 2:
            continue
        if _is_walkable_outdoor_way(tags):
            walk_ways.append(nds)
        elif "building" in tags:
            ring = [(osm_nodes[n][0], osm_nodes[n][1]) for n in nds]
            building_polys.append((ring, set(nds)))

    # Restrict to OSM nodes within 190m of any WatMap building (drops off-campus subdivisions/parks)
    # while keeping full campus connectivity, then take the largest connected component.
    on_campus_nodes = {
        nid
        for nid, (lat, lng, _) in osm_nodes.items()
        if any(haversine_meters(lat, lng, b["lat"], b["lng"]) <= 190.0 for b in store.buildings)
    }

    # Build raw undirected graph on walkable on-campus OSM nodes
    raw_adj: dict[int, set[int]] = defaultdict(set)
    for nds in walk_ways:
        for i in range(len(nds) - 1):
            u, v = nds[i], nds[i + 1]
            if u != v and u in on_campus_nodes and v in on_campus_nodes:
                raw_adj[u].add(v)
                raw_adj[v].add(u)

    if not raw_adj:
        raise RuntimeError("No walkable OSM edges extracted from Overpass data.")

    # Merge close OSM nodes (<= 22.0m, e.g. crosswalk curb ramps & parallel sidewalk triangles) via grid hashing
    cell_deg = 0.00022  # ~24m
    grid: dict[tuple[int, int], list[int]] = defaultdict(list)
    parent: dict[int, int] = {u: u for u in raw_adj}

    def find_rep(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for nid in sorted(raw_adj):
        lat, lng, _ = osm_nodes[nid]
        gx, gy = int(lat / cell_deg), int(lng / cell_deg)
        merged_to: int | None = None
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for other in grid.get((gx + dx, gy + dy), ()):
                    olat, olng, _ = osm_nodes[other]
                    if haversine_meters(lat, lng, olat, olng) <= 22.0:
                        merged_to = find_rep(other)
                        break
                if merged_to is not None:
                    break
            if merged_to is not None:
                break
        if merged_to is not None:
            parent[nid] = merged_to
        else:
            grid[(gx, gy)].append(nid)

    merged_adj: dict[int, set[int]] = defaultdict(set)
    for u, nbrs in raw_adj.items():
        ru = find_rep(u)
        for v in nbrs:
            rv = find_rep(v)
            if ru != rv:
                merged_adj[ru].add(rv)
                merged_adj[rv].add(ru)
    raw_adj = merged_adj

    # Keep only the largest connected component
    visited: set[int] = set()
    best_comp: set[int] = set()
    for start in raw_adj:
        if start in visited:
            continue
        comp: set[int] = set()
        q = deque([start])
        visited.add(start)
        while q:
            cur = q.popleft()
            comp.add(cur)
            for nxt in raw_adj[cur]:
                if nxt not in visited:
                    visited.add(nxt)
                    q.append(nxt)
        if len(comp) > len(best_comp):
            best_comp = comp

    lcc_adj: dict[int, set[int]] = {
        u: {v for v in raw_adj[u] if v in best_comp} for u in best_comp
    }
    lcc_list = list(best_comp)

    # Precompute which OSM nodes lie strictly inside any OSM building polygon
    inside_any_bldg: set[int] = set()
    for nid in lcc_list:
        lat, lng, _ = osm_nodes[nid]
        if any(_point_in_polygon(lat, lng, ring) for ring, _ in building_polys):
            inside_any_bldg.add(nid)

    # Precompute OSM polygon rings per building (containing center, or within 25m for courtyard centers)
    bldg_rings: dict[str, list[list[tuple[float, float]]]] = {}
    bldg_poly_nodes: dict[str, set[int]] = {}
    for b in store.buildings:
        rings_for_b: list[list[tuple[float, float]]] = []
        nodes_for_b: set[int] = set()
        for ring, nd_set in building_polys:
            if _point_in_polygon(b["lat"], b["lng"], ring):
                rings_for_b.append(ring)
                nodes_for_b.update({find_rep(n) for n in nd_set if n in parent} & best_comp)
        if not rings_for_b:
            for ring, nd_set in building_polys:
                if any(haversine_meters(b["lat"], b["lng"], pt[0], pt[1]) <= 25.0 for pt in ring):
                    rings_for_b.append(ring)
                    nodes_for_b.update({find_rep(n) for n in nd_set if n in parent} & best_comp)
        bldg_rings[b["id"]] = rings_for_b
        bldg_poly_nodes[b["id"]] = nodes_for_b

    # Snap each outdoor-accessible building onto 1-2 well-separated nearby OSM nodes
    protected_nodes: set[int] = set()
    # Store (building, hub_loc, osm_nid, entrance_lat, entrance_lng)
    building_connectors: list[tuple[dict[str, Any], dict[str, Any], int, float, float]] = []

    for b in store.buildings:
        if b["name"] in NO_OUTDOOR_SNAP_BUILDINGS:
            continue
        hub = store._get_location_from_building(b)
        if not hub:
            raise RuntimeError(f"Building {b['name']} has no hub location.")

        containing_rings = bldg_rings.get(b["id"], [])
        poly_ent_nodes = bldg_poly_nodes.get(b["id"], set())

        scored: list[tuple[float, float, int]] = []
        for nid in lcc_list:
            if nid in inside_any_bldg and nid not in entrance_node_ids:
                continue
            lat, lng, _ = osm_nodes[nid]
            d = haversine_meters(hub["lat"], hub["lng"], lat, lng)
            if d <= 115.0:
                bonus = 0.0
                if nid in entrance_node_ids:
                    bonus -= 18.0
                if nid in poly_ent_nodes:
                    bonus -= 12.0
                scored.append((d + bonus, d, nid))

        scored.sort()
        chosen: list[int] = []
        for _, real_d, nid in scored:
            if real_d > 90.0 and chosen:
                continue
            lat, lng, _ = osm_nodes[nid]
            if any(
                haversine_meters(lat, lng, osm_nodes[c][0], osm_nodes[c][1]) < 45.0
                for c in chosen
            ):
                continue
            chosen.append(nid)
            if len(chosen) >= 2:
                break

        if not chosen:
            candidates = [n for n in lcc_list if n not in inside_any_bldg] or lcc_list
            nearest_nid = min(
                candidates,
                key=lambda nid: haversine_meters(
                    hub["lat"], hub["lng"], osm_nodes[nid][0], osm_nodes[nid][1]
                ),
            )
            chosen.append(nearest_nid)

        for nid in chosen:
            protected_nodes.add(nid)
            olat, olng, _ = osm_nodes[nid]
            ent_lat, ent_lng = _perimeter_entrance_point(
                (hub["lat"], hub["lng"]), (olat, olng), containing_rings
            )
            building_connectors.append((b, hub, nid, ent_lat, ent_lng))

    # Iteratively prune degree-1 dead-end spurs that are not snapped to any building
    pruned_adj: dict[int, set[int]] = {u: set(nbrs) for u, nbrs in lcc_adj.items()}
    leaf_q = deque(
        [u for u, nbrs in pruned_adj.items() if len(nbrs) <= 1 and u not in protected_nodes]
    )
    while leaf_q:
        u = leaf_q.popleft()
        if u not in pruned_adj or u in protected_nodes or len(pruned_adj[u]) > 1:
            continue
        nbrs = list(pruned_adj.pop(u))
        for v in nbrs:
            if v in pruned_adj:
                pruned_adj[v].discard(u)
                if len(pruned_adj[v]) <= 1 and v not in protected_nodes:
                    leaf_q.append(v)

    # Identify junction nodes (degree != 2 or protected)
    junctions: set[int] = {
        u for u, nbrs in pruned_adj.items() if u in protected_nodes or len(nbrs) != 2
    }

    # Contract degree-2 chains between junctions into simplified OUTSIDE edges
    visited_directed: set[tuple[int, int]] = set()
    best_edges: dict[tuple[int, int], list[tuple[float, float]]] = {}

    def _record_chain(u: int, v: int, full_pts: list[tuple[float, float]]) -> None:
        if u == v:
            return
        if u > v:
            u, v = v, u
            full_pts = list(reversed(full_pts))
        simplified = douglas_peucker(full_pts, epsilon_m=2.5)
        length = polyline_length_m(simplified)
        key = (u, v)
        if key not in best_edges or length < polyline_length_m(best_edges[key]):
            best_edges[key] = simplified

    for j_start in sorted(junctions):
        for nxt in sorted(pruned_adj.get(j_start, ())):
            if (j_start, nxt) in visited_directed:
                continue
            chain_nodes = [j_start, nxt]
            prev = j_start
            cur = nxt
            visited_directed.add((prev, cur))
            while cur not in junctions:
                nbrs = [n for n in pruned_adj[cur] if n != prev]
                if not nbrs:
                    break
                nxt2 = nbrs[0]
                visited_directed.add((cur, nxt2))
                chain_nodes.append(nxt2)
                prev, cur = cur, nxt2
            if cur in junctions:
                visited_directed.add((cur, prev))
                pts = [(osm_nodes[n][0], osm_nodes[n][1]) for n in chain_nodes]
                _record_chain(j_start, cur, pts)

    # Handle any leftover pure degree-2 isolated cycle (if any exists)
    for u in sorted(pruned_adj):
        if u in junctions:
            continue
        for nxt in sorted(pruned_adj[u]):
            if (u, nxt) in visited_directed:
                continue
            junctions.add(u)
            chain_nodes = [u, nxt]
            prev, cur = u, nxt
            visited_directed.add((prev, cur))
            while cur != u and cur not in junctions:
                nbrs = [n for n in pruned_adj[cur] if n != prev]
                if not nbrs:
                    break
                nxt2 = nbrs[0]
                visited_directed.add((cur, nxt2))
                chain_nodes.append(nxt2)
                prev, cur = cur, nxt2
            if len(chain_nodes) >= 3:
                mid = chain_nodes[len(chain_nodes) // 2]
                junctions.add(mid)
                mid_idx = len(chain_nodes) // 2
                _record_chain(
                    u, mid, [(osm_nodes[n][0], osm_nodes[n][1]) for n in chain_nodes[: mid_idx + 1]]
                )
                _record_chain(
                    mid, cur, [(osm_nodes[n][0], osm_nodes[n][1]) for n in chain_nodes[mid_idx:]]
                )

    # Create deterministic UUIDs for kept OSM junction locations
    osm_loc_records: list[dict[str, Any]] = []
    osm_id_to_loc: dict[int, dict[str, Any]] = {}
    used_nids = {u for u, _ in best_edges} | {v for _, v in best_edges} | protected_nodes

    for nid in sorted(used_nids):
        if nid not in pruned_adj:
            continue
        lat, lng, _ = osm_nodes[nid]
        lid = str(uuid.uuid5(uuid.NAMESPACE_URL, f"watmap:osm-node:{nid}"))
        rec = {
            "id": lid,
            "name": f"OSM-{nid}",
            "lat": round(lat, 7),
            "lng": round(lng, 7),
            "floor": 1,
            "building_id": None,
        }
        osm_loc_records.append(rec)
        osm_id_to_loc[nid] = rec

    osm_path_records: list[dict[str, Any]] = []
    for (u, v), full_pts in sorted(best_edges.items()):
        la = osm_id_to_loc[u]
        lb = osm_id_to_loc[v]
        wps = [[round(p[0], 7), round(p[1], 7)] for p in full_pts[1:-1]]
        dist_m = polyline_length_m(full_pts)
        if dist_m > 80.0 and not wps:
            wps = [[round((la["lat"] + lb["lat"]) / 2.0, 7), round((la["lng"] + lb["lng"]) / 2.0, 7)]]
        pid = str(uuid.uuid5(uuid.NAMESPACE_URL, f"watmap:osm-edge:{u}:{v}"))
        osm_path_records.append(
            {
                "id": pid,
                "loc_a_id": la["id"],
                "loc_b_id": lb["id"],
                "path_type": PATH_OUTSIDE,
                "building_id": None,
                "route": {"route": wps} if wps else None,
            }
        )

    # Build perimeter entrance nodes (<BLDG>-F<floor>-E<n>) and hub->entrance->OSM edges
    b_by_id = {b["id"]: b for b in store.buildings}
    existing_non_hub_locs = [
        l
        for l in store.locations
        if l.get("building_id")
        and not store._is_building_hub(l, b_by_id)
        and not ENTRANCE_RE.search(l["name"])
    ]
    new_entrance_locs: list[dict[str, Any]] = []
    entrance_counter: dict[tuple[str, int], int] = defaultdict(int)
    indoor_portal_edges: list[dict[str, Any]] = []
    seen_indoor_pairs: set[tuple[str, str]] = set()
    # Track ground-floor portals/entrances per (bid, floor) connected to hub
    ground_portals_by_bf: dict[tuple[str, int], list[dict[str, Any]]] = defaultdict(list)

    for p in store.paths:
        if p["path_type"] != PATH_OUTSIDE:
            seen_indoor_pairs.add((min(p["loc_a_id"], p["loc_b_id"]), max(p["loc_a_id"], p["loc_b_id"])))

    # Seed ground_portals_by_bf with existing non-entrance portals directly attached to a building's ground hub
    all_existing_by_id = {l["id"]: l for l in store.locations}
    for p in store.paths:
        if p["path_type"] == PATH_OUTSIDE or p["path_type"] == "STAIRS":
            continue
        la = all_existing_by_id.get(p["loc_a_id"])
        lb = all_existing_by_id.get(p["loc_b_id"])
        if not la or not lb:
            continue
        if la.get("building_id") and la.get("building_id") == lb.get("building_id") and la["floor"] == lb["floor"]:
            for u, v in ((la, lb), (lb, la)):
                if store._is_building_hub(u, b_by_id) and not store._is_building_hub(v, b_by_id) and not ENTRANCE_RE.search(v["name"]):
                    if v not in ground_portals_by_bf[(u["building_id"], int(u["floor"]))]:
                        ground_portals_by_bf[(u["building_id"], int(u["floor"]))].append(v)

    def _add_inside_edge(loc_u: dict[str, Any], loc_v: dict[str, Any], tag: str) -> None:
        if loc_u["id"] == loc_v["id"]:
            return
        pair = (min(loc_u["id"], loc_v["id"]), max(loc_u["id"], loc_v["id"]))
        if pair in seen_indoor_pairs:
            return
        seen_indoor_pairs.add(pair)
        dist_m = haversine_meters(loc_u["lat"], loc_u["lng"], loc_v["lat"], loc_v["lng"])
        wps = None
        if dist_m > 80.0:
            wps = {
                "route": [
                    [
                        round((loc_u["lat"] + loc_v["lat"]) / 2.0, 7),
                        round((loc_u["lng"] + loc_v["lng"]) / 2.0, 7),
                    ]
                ]
            }
        pid = str(uuid.uuid5(uuid.NAMESPACE_URL, f"watmap:{tag}:{pair[0]}:{pair[1]}"))
        indoor_portal_edges.append(
            {
                "id": pid,
                "loc_a_id": loc_u["id"],
                "loc_b_id": loc_v["id"],
                "path_type": PATH_INSIDE,
                "building_id": None,
                "route": wps,
            }
        )

    seen_conn_pairs: set[tuple[str, str]] = set()
    for b, hub, nid, ent_lat, ent_lng in building_connectors:
        bid = b["id"]
        floor = int(hub["floor"])
        # Reuse existing same-floor portal/entrance within 15m if available
        chosen_ent: dict[str, Any] | None = None
        best_d = 15.0
        for cand in [*existing_non_hub_locs, *new_entrance_locs]:
            if cand.get("building_id") == bid and int(cand["floor"]) == floor:
                d = haversine_meters(cand["lat"], cand["lng"], ent_lat, ent_lng)
                if d <= best_d:
                    chosen_ent = cand
                    best_d = d

        if chosen_ent is None:
            entrance_counter[(bid, floor)] += 1
            ename = f"{b['name']}-F{floor}-E{entrance_counter[(bid, floor)]}"
            eid = str(uuid.uuid5(uuid.NAMESPACE_URL, f"watmap:entrance:{ename}"))
            chosen_ent = {
                "id": eid,
                "name": ename,
                "lat": ent_lat,
                "lng": ent_lng,
                "floor": floor,
                "building_id": bid,
            }
            new_entrance_locs.append(chosen_ent)

        if chosen_ent not in ground_portals_by_bf[(bid, floor)]:
            ground_portals_by_bf[(bid, floor)].append(chosen_ent)

        _add_inside_edge(hub, chosen_ent, "ent-in")

        osm_loc = osm_id_to_loc[nid]
        pair = (min(chosen_ent["id"], osm_loc["id"]), max(chosen_ent["id"], osm_loc["id"]))
        if pair in seen_conn_pairs:
            continue
        seen_conn_pairs.add(pair)
        dist_m = haversine_meters(chosen_ent["lat"], chosen_ent["lng"], osm_loc["lat"], osm_loc["lng"])
        wps = None
        if dist_m > 80.0:
            wps = {
                "route": [
                    [
                        round((chosen_ent["lat"] + osm_loc["lat"]) / 2.0, 7),
                        round((chosen_ent["lng"] + osm_loc["lng"]) / 2.0, 7),
                    ]
                ]
            }
        pid = str(uuid.uuid5(uuid.NAMESPACE_URL, f"watmap:osm-snap:{chosen_ent['id']}:{osm_loc['id']}"))
        osm_path_records.append(
            {
                "id": pid,
                "loc_a_id": chosen_ent["id"],
                "loc_b_id": osm_loc["id"],
                "path_type": PATH_OUTSIDE,
                "building_id": None,
                "route": wps,
            }
        )

    # Connect all entrances/portals on each building's ground floor directly when inside building footprint
    for (bid, _), plist in ground_portals_by_bf.items():
        if len(plist) < 2:
            continue
        rings = bldg_rings.get(bid, [])
        for i in range(len(plist)):
            for j in range(i + 1, len(plist)):
                pa = (plist[i]["lat"], plist[i]["lng"])
                pb = (plist[j]["lat"], plist[j]["lng"])
                if _segment_inside_building(pa, pb, rings):
                    _add_inside_edge(plist[i], plist[j], "ent-bypass")

    stats = {
        "raw_osm_nodes_in_walk_ways": len(raw_adj),
        "lcc_nodes": len(best_comp),
        "after_spur_prune": len(pruned_adj),
        "contracted_osm_junctions": len(osm_loc_records),
        "osm_outside_edges": len(best_edges),
        "new_perimeter_entrances": len(new_entrance_locs),
        "new_indoor_entrance_edges": len(indoor_portal_edges),
        "building_connectors": len(seen_conn_pairs),
    }
    return osm_loc_records + new_entrance_locs, osm_path_records + indoor_portal_edges, stats


def _prune_protruding_inside_chords(
    osm_data: dict[str, Any],
    store: MapStudioStore,
    kept_locs: list[dict[str, Any]],
    kept_paths: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], int]:
    """Remove protruding portal-to-portal INSIDE bypass chords that cut outside building footprints."""
    osm_nodes: dict[int, tuple[float, float]] = {}
    building_polys: list[list[tuple[float, float]]] = []
    for el in osm_data.get("elements", []):
        if el.get("type") == "node":
            osm_nodes[int(el["id"])] = (float(el["lat"]), float(el["lon"]))
    for el in osm_data.get("elements", []):
        if el.get("type") == "way" and "building" in (el.get("tags") or {}):
            ring = [osm_nodes[int(n)] for n in el.get("nodes", []) if int(n) in osm_nodes]
            if len(ring) >= 4:
                building_polys.append(ring)

    bldg_rings: dict[str, list[list[tuple[float, float]]]] = {}
    for b in store.buildings:
        rings = [r for r in building_polys if _point_in_polygon(b["lat"], b["lng"], r)]
        if not rings:
            rings = [
                r
                for r in building_polys
                if any(haversine_meters(b["lat"], b["lng"], pt[0], pt[1]) <= 25.0 for pt in r)
            ]
        bldg_rings[b["id"]] = rings

    b_by_id = {b["id"]: b for b in store.buildings}
    l_by_id = {l["id"]: l for l in kept_locs}

    # Build adjacency of same-floor INSIDE paths per (bid, floor)
    candidates_to_drop: set[str] = set()
    same_floor_edges: list[dict[str, Any]] = []
    for p in kept_paths:
        if p["path_type"] != PATH_INSIDE:
            continue
        la = l_by_id.get(p["loc_a_id"])
        lb = l_by_id.get(p["loc_b_id"])
        if not la or not lb:
            continue
        bid = la.get("building_id")
        if bid and bid == lb.get("building_id") and int(la.get("floor", 0)) == int(lb.get("floor", 0)):
            same_floor_edges.append(p)
            # Only consider portal-to-portal bypass chords (neither endpoint is a hub)
            if not store._is_building_hub(la, b_by_id) and not store._is_building_hub(lb, b_by_id):
                rings = bldg_rings.get(bid, [])
                raw_wps = (p.get("route") or {}).get("route") or []
                pts = [(la["lat"], la["lng"])] + [(wp[0], wp[1]) for wp in raw_wps] + [(lb["lat"], lb["lng"])]
                if not _polyline_inside_building(pts, rings):
                    candidates_to_drop.add(p["id"])

    # Drop each protruding chord only if its two endpoints remain connected via remaining INSIDE edges
    dropped: set[str] = set()
    for pid in sorted(candidates_to_drop):
        target_p = next(p for p in same_floor_edges if p["id"] == pid)
        la = l_by_id[target_p["loc_a_id"]]
        lb = l_by_id[target_p["loc_b_id"]]
        bid = la["building_id"]
        floor = int(la["floor"])
        adj: dict[str, set[str]] = defaultdict(set)
        for p in kept_paths:
            if p["id"] == pid or p["id"] in dropped or p["path_type"] != PATH_INSIDE:
                continue
            pa = l_by_id.get(p["loc_a_id"])
            pb = l_by_id.get(p["loc_b_id"])
            if pa and pb and pa.get("building_id") == bid and pb.get("building_id") == bid and int(pa["floor"]) == floor and int(pb["floor"]) == floor:
                adj[pa["id"]].add(pb["id"])
                adj[pb["id"]].add(pa["id"])
        # BFS from la to lb
        seen = {la["id"]}
        q = deque([la["id"]])
        connected = False
        while q:
            cur = q.popleft()
            if cur == lb["id"]:
                connected = True
                break
            for nxt in adj.get(cur, ()):
                if nxt not in seen:
                    seen.add(nxt)
                    q.append(nxt)
        if connected:
            dropped.add(pid)

    filtered = [p for p in kept_paths if p["id"] not in dropped]
    return filtered, len(dropped)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true", help="Compute stats without writing assets/data/")
    parser.add_argument("--no-cache", action="store_true", help="Ignore cached Overpass JSON and re-fetch")
    args = parser.parse_args()

    store = MapStudioStore()
    before_summary = store.get_summary()
    before_pac_sunny = store.find_route("PAC", "TRANSIT", weather="sunny")
    before_pac_snowy = store.find_route("PAC", "TRANSIT", weather="snowy")

    # Remove previous outdoor nodes, previous -E<n> entrance nodes, and previous OUTSIDE/entrance paths
    old_ent_ids = {l["id"] for l in store.locations if ENTRANCE_RE.search(l["name"])}
    kept_locs = [
        l
        for l in store.locations
        if (
            (l.get("building_id") is not None and l["id"] not in old_ent_ids)
            or l["name"].startswith(("TUNNEL_JCT_", "BRIDGE_JCT_"))
        )
    ]
    kept_paths = [
        p
        for p in store.paths
        if p["path_type"] != PATH_OUTSIDE
        and p["loc_a_id"] not in old_ent_ids
        and p["loc_b_id"] not in old_ent_ids
    ]

    # Temporarily filter store to clean base before snapping so old -E<n> nodes are ignored
    osm_data = fetch_osm_data(use_cache=not args.no_cache)
    kept_paths, pruned_inside_count = _prune_protruding_inside_chords(osm_data, store, kept_locs, kept_paths)
    print(f"Pruned protruding indoor bypass chords: {pruned_inside_count}")

    store._push_undo()
    store.locations = kept_locs
    store.paths = kept_paths

    added_locs, added_paths, stats = build_contracted_osm_graph(osm_data, store)
    print("OSM Graph Stats:", json.dumps(stats, indent=2))

    store.locations = kept_locs + added_locs
    store.paths = kept_paths + added_paths

    if args.dry_run:
        # Run in-memory diagnostics without touching disk
        diag = store.run_diagnostics(limit=500)
        after_pac_sunny = store.find_route("PAC", "TRANSIT", weather="sunny")
        after_pac_snowy = store.find_route("PAC", "TRANSIT", weather="snowy")
        print("DRY-RUN Diagnostics:", diag["total"], diag["severity_counts"], diag["code_counts"])
        print(f"DRY-RUN PAC->TRANSIT sunny: {before_pac_sunny.get('total_meters')}m -> {after_pac_sunny.get('total_meters')}m")
        print(f"DRY-RUN PAC->TRANSIT snowy: {before_pac_snowy.get('total_meters')}m -> {after_pac_snowy.get('total_meters')}m")
        return

    store._save()
    after_summary = store.get_summary()
    diag = store.run_diagnostics(limit=500)

    print("BEFORE:", before_summary)
    print("AFTER :", after_summary)
    print("DIAG  :", diag["total"], diag["severity_counts"], diag["code_counts"])

    bnames = [b["name"] for b in store.buildings]
    unreachable = []
    for a in bnames:
        for b in bnames:
            if a != b and not store.find_route(a, b, weather="sunny").get("found"):
                unreachable.append((a, b))
    print(f"Reachability ({len(bnames)*(len(bnames)-1)} pairs): unreachable={len(unreachable)}")

    after_pac_sunny = store.find_route("PAC", "TRANSIT", weather="sunny")
    after_pac_snowy = store.find_route("PAC", "TRANSIT", weather="snowy")
    print(
        f"PAC -> TRANSIT (sunny): {before_pac_sunny['total_meters']}m ({before_pac_sunny['total_minutes']}min) -> "
        f"{after_pac_sunny['total_meters']}m ({after_pac_sunny['total_minutes']}min)"
    )
    for st in after_pac_sunny["steps"]:
        print("  SUNNY STEP:", st["prefix"], st["highlight"])
    print(
        f"PAC -> TRANSIT (snowy): {before_pac_snowy['total_meters']}m ({before_pac_snowy['total_minutes']}min) -> "
        f"{after_pac_snowy['total_meters']}m ({after_pac_snowy['total_minutes']}min)"
    )


if __name__ == "__main__":
    main()
