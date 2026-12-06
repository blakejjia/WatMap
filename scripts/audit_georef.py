#!/usr/bin/env python3
"""Audit applied floor-plan georeferencing against hand-placed entrance nodes.

For every building and floor it:
  1. reads the calibrated FloorPlan from assets/data/floor_plans.json,
  2. inverts the pixel<->latlng affine,
  3. maps each existing `-E<n>` entrance node to a pixel,
  4. measures its distance to the plan image's opaque silhouette (in metres).

A correct calibration puts entrances on the wall line (a few metres at most);
a wrong orientation throws them across the building. Prints a per-building
PASS / CHECK verdict plus the worst floor so an agent can re-run georef with
refine flags.

Usage:
    python scripts/audit_georef.py
    python scripts/audit_georef.py --buildings MC QNC --json out.json
"""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
from pathlib import Path

import numpy as np

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "scripts"))

from georef_floorplan import silhouettes  # noqa: E402

M_PER_DEG_LAT = 111320.0


def m_per_deg_lng(lat: float) -> float:
    return M_PER_DEG_LAT * math.cos(math.radians(lat))


def pixel_to_latlng(plan: dict, x: float, y: float) -> tuple[float, float]:
    tl = plan["corners"]["top_left"]
    bl = plan["corners"]["bottom_left"]
    br = plan["corners"]["bottom_right"]
    w = float(plan["image_width"])
    h = float(plan["image_height"])
    s = x / w if w else 0.0
    t = y / h if h else 0.0
    lat = tl[0] + s * (br[0] - bl[0]) + t * (bl[0] - tl[0])
    lng = tl[1] + s * (br[1] - bl[1]) + t * (bl[1] - tl[1])
    return lat, lng


def latlng_to_pixel(plan: dict, lat: float, lng: float) -> tuple[float, float]:
    """Invert the 3-corner affine."""
    tl = np.array(plan["corners"]["top_left"], dtype=float)
    bl = np.array(plan["corners"]["bottom_left"], dtype=float)
    br = np.array(plan["corners"]["bottom_right"], dtype=float)
    w = float(plan["image_width"])
    h = float(plan["image_height"])
    # [lat, lng] = tl + s*(br-bl) + t*(bl-tl) ; solve 2x2
    a = np.array([[br[0] - bl[0], bl[0] - tl[0]], [br[1] - bl[1], bl[1] - tl[1]]], dtype=float)
    b = np.array([lat - tl[0], lng - tl[1]], dtype=float)
    try:
        st = np.linalg.solve(a, b)
    except np.linalg.LinAlgError:
        return 0.0, 0.0
    return float(st[0] * w), float(st[1] * h)


def dist_to_silhouette(plan: dict, lat: float, lng: float) -> float:
    """Metres from (lat,lng) to the plan image's opaque silhouette."""
    webp = REPO_ROOT / plan["image_asset"]
    if not webp.exists():
        return 999.0
    rings = silhouettes(webp)
    if not rings:
        return 999.0
    px = np.vstack(rings)
    # Convert silhouette pixels to geo, then measure in metres around the point
    s = m_per_deg_lng(lat)
    x = (px[:, 0] / float(plan["image_width"]))
    y = (px[:, 1] / float(plan["image_height"]))
    tl = plan["corners"]["top_left"]
    bl = plan["corners"]["bottom_left"]
    br = plan["corners"]["bottom_right"]
    lat_v = tl[0] + x * (br[0] - bl[0]) + y * (bl[0] - tl[0])
    lng_v = tl[1] + x * (br[1] - bl[1]) + y * (bl[1] - tl[1])
    dx = (lng_v - lng) * s
    dy = (lat_v - lat) * M_PER_DEG_LAT
    return float(np.sqrt(dx * dx + dy * dy).min())


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--buildings", nargs="*", default=None)
    ap.add_argument("--json", default=None)
    args = ap.parse_args()

    buildings = json.loads((REPO_ROOT / "assets/data/buildings.json").read_text(encoding="utf-8"))
    locations = json.loads((REPO_ROOT / "assets/data/locations.json").read_text(encoding="utf-8"))
    plans = json.loads((REPO_ROOT / "assets/data/floor_plans.json").read_text(encoding="utf-8"))
    plans_by = {}
    for p in plans:
        plans_by.setdefault(p["building_name"], {})[int(p["floor"])] = p

    results = {}
    for b in buildings:
        name = b["name"]
        if args.buildings and name not in args.buildings:
            continue
        if name not in plans_by:
            continue
        ents = [
            l for l in locations
            if l.get("building_id") == b["id"] and re.match(r"^.+-E\d+$", l.get("name", ""))
        ]
        per_floor = {}
        for loc in ents:
            fl = int(loc.get("floor", 0))
            plan = plans_by[name].get(fl)
            if plan is None:
                continue
            d = dist_to_silhouette(plan, loc["lat"], loc["lng"])
            per_floor.setdefault(fl, []).append((loc["name"], d))
        if not per_floor:
            # No entrances on a calibrated floor: score against the median floor
            fl = sorted(plans_by[name])[0]
            plan = plans_by[name][fl]
            d = dist_to_silhouette(plan, b["lat"], b["lng"])
            per_floor[fl] = [("(building centre)", d)]
        all_d = [d for v in per_floor.values() for _, d in v]
        # A plan is well-calibrated if at least one door per floor lands on the
        # wall. Many hand-placed entrances sit a little outside the drawn
        # silhouette (vestibules/arcades/OSM vs CAD), so the *best* door is the
        # robust indicator: it can only be near the wall if the affine is right.
        floor_best = [min(d for _, d in v) for v in per_floor.values()]
        worst = max(all_d)
        best = max(floor_best)  # worst floor's best door
        if best <= 4.0:
            verdict = "PASS"
        elif best <= 10.0:
            verdict = "CHECK"
        else:
            verdict = "BAD"
        results[name] = {
            "floors_calibrated": sorted(plans_by[name]),
            "entrance_distances": {k: [(n, round(d, 2)) for n, d in v] for k, v in per_floor.items()},
            "worst_m": round(worst, 2),
            "best_per_floor_m": round(best, 2),
            "verdict": verdict,
        }

    for name in sorted(results, key=lambda n: -results[n]["best_per_floor_m"]):
        r = results[name]
        print(
            f"{name:5} {r['verdict']:5} best={r['best_per_floor_m']:5.2f}m "
            f"worst={r['worst_m']:6.2f}m  floors={r['floors_calibrated']}"
        )
    n_bad = sum(1 for r in results.values() if r["verdict"] == "BAD")
    n_check = sum(1 for r in results.values() if r["verdict"] == "CHECK")
    n_pass = sum(1 for r in results.values() if r["verdict"] == "PASS")
    print(f"\nPASS {n_pass}  CHECK {n_check}  BAD {n_bad}  (of {len(results)})")
    if args.json:
        Path(args.json).write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()