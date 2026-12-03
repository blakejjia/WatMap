#!/usr/bin/env python3
"""Convert WatMap CSV exports into validated static JSON assets.

Usage:
    python3 scripts/csv_to_json.py --input-dir /path/to/csvs --output-dir assets/data
"""

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path
from typing import Any


def _parse_optional_json(raw: str | None) -> Any:
    if raw is None or raw.strip() == "":
        return None
    return json.loads(raw)


def _parse_optional_str(raw: str | None) -> str | None:
    if raw is None or raw.strip() == "":
        return None
    return raw.strip()


def convert(input_dir: Path, output_dir: Path) -> None:
    buildings_csv = input_dir / "buildings_rows.csv"
    locations_csv = input_dir / "locations_rows.csv"
    paths_csv = input_dir / "paths_rows.csv"

    with buildings_csv.open("r", encoding="utf-8", newline="") as f:
        raw_buildings = list(csv.DictReader(f))
    with locations_csv.open("r", encoding="utf-8", newline="") as f:
        raw_locations = list(csv.DictReader(f))
    with paths_csv.open("r", encoding="utf-8", newline="") as f:
        raw_paths = list(csv.DictReader(f))

    buildings: list[dict[str, Any]] = []
    building_ids: set[str] = set()
    for row in raw_buildings:
        bid = row["id"].strip()
        if bid in building_ids:
            raise ValueError(f"Duplicate building id: {bid}")
        building_ids.add(bid)
        buildings.append(
            {
                "id": bid,
                "name": row["name"].strip(),
                "full_name": row["full_name"].strip(),
                "lat": float(row["lat"]),
                "lng": float(row["lng"]),
                "main_floor": int(row["main_floor"]),
                "description": _parse_optional_str(row.get("description")),
                "other_info": _parse_optional_json(row.get("other_info")),
            }
        )

    locations: list[dict[str, Any]] = []
    location_ids: set[str] = set()
    for row in raw_locations:
        lid = row["id"].strip()
        if lid in location_ids:
            raise ValueError(f"Duplicate location id: {lid}")
        location_ids.add(lid)
        bid = _parse_optional_str(row.get("building_id"))
        if bid is not None and bid not in building_ids:
            raise ValueError(f"Location {lid} references unknown building_id {bid}")
        locations.append(
            {
                "id": lid,
                "name": row["name"].strip(),
                "lat": float(row["lat"]),
                "lng": float(row["lng"]),
                "floor": int(row["floor"]) if row.get("floor", "").strip() else 0,
                "building_id": bid,
            }
        )

    paths: list[dict[str, Any]] = []
    path_ids: set[str] = set()
    valid_types = {
        "OUTSIDE",
        "INSIDE",
        "STAIRS",
        "TUNNEL",
        "BRIDGE",
        "BRIEFLY_OUTSIDE",
    }
    for row in raw_paths:
        pid = row["id"].strip()
        if pid in path_ids:
            raise ValueError(f"Duplicate path id: {pid}")
        path_ids.add(pid)
        loc_a = row["loc_a_id"].strip()
        loc_b = row["loc_b_id"].strip()
        if loc_a not in location_ids:
            raise ValueError(f"Path {pid} references unknown loc_a_id {loc_a}")
        if loc_b not in location_ids:
            raise ValueError(f"Path {pid} references unknown loc_b_id {loc_b}")
        ptype = row["path_type"].strip()
        if ptype not in valid_types:
            raise ValueError(f"Path {pid} has unknown path_type {ptype}")
        bid = _parse_optional_str(row.get("building_id"))
        if bid is not None and bid not in building_ids:
            raise ValueError(f"Path {pid} references unknown building_id {bid}")
        paths.append(
            {
                "id": pid,
                "loc_a_id": loc_a,
                "loc_b_id": loc_b,
                "path_type": ptype,
                "building_id": bid,
                "route": _parse_optional_json(row.get("route")),
            }
        )

    buildings.sort(key=lambda item: item["name"])
    locations.sort(key=lambda item: item["name"])
    paths.sort(key=lambda item: item["id"])

    output_dir.mkdir(parents=True, exist_ok=True)
    for filename, payload in [
        ("buildings.json", buildings),
        ("locations.json", locations),
        ("paths.json", paths),
    ]:
        out_path = output_dir / filename
        out_path.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        print(f"Wrote {len(payload)} records -> {out_path} ({out_path.stat().st_size} bytes)")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--input-dir",
        type=Path,
        default=Path("."),
        help="Directory containing buildings_rows.csv, locations_rows.csv, paths_rows.csv",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path("assets/data"),
        help="Output directory for generated JSON assets",
    )
    args = parser.parse_args()
    convert(args.input_dir, args.output_dir)


if __name__ == "__main__":
    main()
