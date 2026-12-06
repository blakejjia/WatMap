#!/usr/bin/env python3
"""Write a per-building onboarding brief under raw_floorplans/<BLDG>/_work/BRIEF.md.

Gives a subagent everything it needs without reading large JSON files: floors,
grid preview paths, existing nodes to preserve, and the exact commands to run.

Usage:
    python scripts/write_briefs.py
    python scripts/write_briefs.py --buildings AL MC
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))

from tools.map_studio.store import MapStudioStore  # noqa: E402

BUILDINGS = [
    "AL", "B2", "BMH", "C2", "CPH", "DC", "DWE", "E2", "E3", "E5", "E6", "EIT",
    "ERC", "ESC", "EV1", "EV2", "EV3", "HH", "LIB", "M3", "MC", "ML", "NH",
    "OPT", "PAS", "PHY", "QNC", "RCH", "STC", "SCH", "SLC", "TC", "ECH",
    "EC1", "EC2", "EC3", "EC4", "EC5", "GSC", "COM", "HS", "FED", "UC", "CIF",
    "AVR", "B1",
]

NOTE = """\
# {b} — {full}  (main floor: {main_floor})

Source of truth for this task:
- `docs/INDOOR_ONBOARDING_GUIDE.md` (naming + quirks)
- `docs/INDOOR_SPEC_FORMAT.md` (the exact JSON you write)
- `.agents/skills/watmap-indoor-onboarding/SKILL.md`

## Floor plans (already cleaned, gridded, and georeferenced)

{floors}

Overlays for eyeballing alignment: `raw_floorplans/{b}/_work/overlay_<floor>.png`
(north-up, red = OSM outline). If a floor looks misplaced, re-run
`python scripts/georef_floorplan.py --building {b} --floor <n> --refine-dx .. --refine-dy .. --apply`.

## Existing nodes you MUST preserve

{existing}

## Write your spec to

`raw_floorplans/{b}/_work/indoor_spec.json`

## Then

```bash
python scripts/studio_cli.py apply-spec raw_floorplans/{b}/_work/indoor_spec.json
python scripts/studio_cli.py diagnostics --building {b}
```

`diagnostics` must report **0 errors** for this building. Ignore pre-existing
`VERTICAL_SAME_FLOOR`-free, `INDOOR_*` and route warnings on floors you did not
touch, but fix anything your spec introduced. Test a same-building cross-floor
room-to-room route and a route from MC.
"""


def floor_lines(st: MapStudioStore, b: dict) -> str:
    man_path = REPO_ROOT / "raw_floorplans" / b["name"] / "_work" / "manifest.json"
    geo_path = man_path.parent / "georef.json"
    geo = json.loads(geo_path.read_text(encoding="utf-8")) if geo_path.exists() else {}
    if not man_path.exists():
        return "(no processed floor plans)"
    man = json.loads(man_path.read_text(encoding="utf-8"))
    rows = []
    for m in man:
        fl = int(m["floor"])
        g = geo.get(str(fl), {})
        flag = ""
        if g.get("fit_iou") is not None and g["fit_iou"] < 0.55:
            flag = f"  ⚠ iou={g['fit_iou']}"
        rows.append(
            f"- F{fl:<3} label `{m['floor_label']}`  grid: `{m['grid_preview']}`  "
            f"({m['image_width']}×{m['image_height']}){flag}"
        )
    return "\n".join(rows)


def existing_lines(st: MapStudioStore, b: dict) -> str:
    locs = [l for l in st.locations if l.get("building_id") == b["id"]]
    if not locs:
        return "(none — this building has no existing locations)"
    kinds = Counter(l.get("kind") for l in locs)
    out = [
        "```",
        f"total {len(locs)} nodes: " + ", ".join(f"{k or 'unclassified'}={v}" for k, v in kinds.most_common()),
        "```",
        "",
    ]
    special = [l for l in locs if re.search(r"-(E\d+|P\d+|S\d+|ELV\d+|F\d+)$", l["name"]) or l.get("kind") in ("hub", "entrance", "portal")]
    if special:
        out.append("Key nodes (name — floor — id):")
        for l in sorted(special, key=lambda x: x["name"]):
            out.append(f"- `{l['name']}` F{l.get('floor')} — {l['id']} {'(kind=' + str(l.get('kind')) + ')' if l.get('kind') else ''}")
    return "\n".join(out)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--buildings", nargs="*", default=None)
    args = ap.parse_args()
    st = MapStudioStore()
    for name in args.buildings or BUILDINGS:
        b = st._resolve_building(name)
        if b is None:
            print(f"skip {name}: unknown building")
            continue
        work = REPO_ROOT / "raw_floorplans" / b["name"] / "_work"
        if not work.exists():
            continue
        text = NOTE.format(
            b=b["name"],
            full=b["full_name"],
            main_floor=b["main_floor"],
            floors=floor_lines(st, b),
            existing=existing_lines(st, b),
        )
        (work / "BRIEF.md").write_text(text, encoding="utf-8")
        print(f"wrote {work / 'BRIEF.md'}")


if __name__ == "__main__":
    main()