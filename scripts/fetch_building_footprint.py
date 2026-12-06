#!/usr/bin/env python3
"""Fetch OSM building footprint polygon around a WatMap building to assist floor-plan georeferencing.

Usage:
    python scripts/fetch_building_footprint.py --building B1
"""

from __future__ import annotations

import argparse
import json
import math
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]

OVERPASS_MIRRORS = (
    "https://overpass-api.de/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
    "https://maps.mail.ru/osm/tools/overpass/api/interpreter",
)


def haversine_m(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    r = 6371000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.atan2(math.sqrt(a), math.sqrt(max(0.0, 1.0 - a)))


def _fetch_via_osm_api(lat: float, lng: float, radius_m: int) -> list[dict[str, Any]]:
    dlat = radius_m / 111320.0
    dlng = radius_m / (111320.0 * max(0.2, math.cos(math.radians(lat))))
    url = (
        "https://api.openstreetmap.org/api/0.6/map"
        f"?bbox={lng - dlng:.6f},{lat - dlat:.6f},{lng + dlng:.6f},{lat + dlat:.6f}"
    )
    req = urllib.request.Request(url, headers={"User-Agent": "WatMap-Indoor-Tool/1.0"})
    with urllib.request.urlopen(req, timeout=15) as resp:
        xml_bytes = resp.read()
    root = ET.fromstring(xml_bytes)
    nodes = {
        el.attrib["id"]: (float(el.attrib["lat"]), float(el.attrib["lon"]))
        for el in root.findall("node")
    }
    ways: list[dict[str, Any]] = []
    for way in root.findall("way"):
        tags = {t.attrib["k"]: t.attrib["v"] for t in way.findall("tag")}
        if "building" not in tags:
            continue
        pts = [nodes[nd.attrib["ref"]] for nd in way.findall("nd") if nd.attrib["ref"] in nodes]
        if len(pts) < 3:
            continue
        c_lat = sum(p[0] for p in pts) / len(pts)
        c_lng = sum(p[1] for p in pts) / len(pts)
        ways.append(
            {
                "osm_id": int(way.attrib["id"]),
                "name": tags.get("name"),
                "ref": tags.get("ref"),
                "dist_m": round(haversine_m(lat, lng, c_lat, c_lng), 1),
                "center": [round(c_lat, 7), round(c_lng, 7)],
                "points": [[round(p[0], 7), round(p[1], 7)] for p in pts],
            }
        )
    ways.sort(key=lambda w: w["dist_m"])
    return ways


def fetch_footprint(lat: float, lng: float, radius_m: int = 90) -> list[dict[str, Any]]:
    try:
        ways = _fetch_via_osm_api(lat, lng, radius_m)
        if ways:
            return ways
    except Exception:
        pass

    query = f"""
[out:json][timeout:15];
(
  way["building"](around:{radius_m},{lat},{lng});
);
out body;
>;
out skel qt;
"""
    data = None
    last_err = None
    for url in OVERPASS_MIRRORS:
        try:
            req = urllib.request.Request(
                url,
                data=urllib.parse.urlencode({"data": query}).encode("utf-8"),
                headers={"User-Agent": "WatMap-Indoor-Tool/1.0"},
            )
            with urllib.request.urlopen(req, timeout=18) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            break
        except Exception as exc:
            last_err = exc
            continue
    if data is None:
        raise RuntimeError(f"All Overpass mirrors failed: {last_err}")

    nodes = {el["id"]: (el["lat"], el["lon"]) for el in data["elements"] if el["type"] == "node"}
    ways: list[dict[str, Any]] = []
    for el in data["elements"]:
        if el["type"] != "way" or "tags" not in el:
            continue
        pts = [nodes[nid] for nid in el.get("nodes", []) if nid in nodes]
        if len(pts) < 3:
            continue
        c_lat = sum(p[0] for p in pts) / len(pts)
        c_lng = sum(p[1] for p in pts) / len(pts)
        ways.append(
            {
                "osm_id": el["id"],
                "name": el["tags"].get("name"),
                "ref": el["tags"].get("ref"),
                "dist_m": round(haversine_m(lat, lng, c_lat, c_lng), 1),
                "center": [round(c_lat, 7), round(c_lng, 7)],
                "points": [[round(p[0], 7), round(p[1], 7)] for p in pts],
            }
        )
    ways.sort(key=lambda w: w["dist_m"])
    return ways


def main() -> None:
    parser = argparse.ArgumentParser(description="Fetch OSM building footprint for WatMap georeferencing.")
    parser.add_argument("--building", required=True, help="Building short name (e.g. B1).")
    parser.add_argument("--radius", type=int, default=90, help="Search radius in meters.")
    parser.add_argument("--out", help="Optional JSON output path.")
    args = parser.parse_args()

    buildings = json.loads((REPO_ROOT / "assets/data/buildings.json").read_text(encoding="utf-8"))
    target = next((b for b in buildings if b["name"].lower() == args.building.strip().lower()), None)
    if not target:
        raise SystemExit(f"Unknown building: {args.building}")

    ways = fetch_footprint(target["lat"], target["lng"], radius_m=args.radius)
    if args.out:
        out_p = Path(args.out)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        out_p.write_text(json.dumps(ways, indent=2) + "\n", encoding="utf-8")
        print(f"Saved {len(ways)} candidate OSM polygon(s) to {out_p}")
    else:
        for w in ways[:5]:
            print(f"OSM way {w['osm_id']} name={w['name']!r} ref={w['ref']!r} dist={w['dist_m']}m pts={len(w['points'])}")
            lats = [p[0] for p in w["points"]]
            lngs = [p[1] for p in w["points"]]
            print(f"  bbox: S={min(lats):.7f} N={max(lats):.7f} W={min(lngs):.7f} E={max(lngs):.7f}")
            print(f"  vertices: {w['points']}")


if __name__ == "__main__":
    main()
