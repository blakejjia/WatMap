#!/usr/bin/env python3
"""Report which OSM way each building's georef chose, plus its area/distance."""
import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import georef_floorplan as g  # noqa: E402

names = sys.argv[1:] or [
    "DC", "DWE", "EC2", "SLC", "ML", "E5", "TC", "PAS", "B2", "OPT", "PHY",
    "EC4", "EC1", "HH", "MC", "STC", "EIT", "ESC", "EV2", "ERC", "E2",
]
for b in names:
    p = ROOT / "raw_floorplans" / b / "_work" / "osm.json"
    if not p.exists():
        print(f"{b}: no osm.json")
        continue
    ways = json.loads(p.read_text(encoding="utf-8"))
    w = g.pick_osm_way(b, ways)
    pts = np.array(w["points"], float)
    lat0, lng0 = pts.mean(axis=0)
    area = abs(g.polygon_area(g.to_local_m(pts, lat0, lng0)))
    print(f"{b:4} {w['osm_id']:>12} {str(w.get('name'))[:45]:45} dist={w['dist_m']:6} area={area:7.0f}")