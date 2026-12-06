---
name: watmap-indoor-onboarding
description: Onboard a UWaterloo building's CAD floor-plan PDFs and room-level indoor navigation graph into WatMap using deterministic preprocessing scripts and WatMap Studio MCP tools with minimal token usage.
---

# WatMap Indoor Onboarding Skill

Use this skill whenever asked to add indoor floor plans, calibrate building blueprints, or digitize indoor corridors/rooms/stairs/elevators for a campus building (`<BLDG>`).

## Required Reading (Read ONLY These First)

1. Read `docs/INDOOR_ONBOARDING_GUIDE.md` for the full naming convention, schema, quirk cheat-sheet, and worked `B1` reference.
2. **NEVER read** `assets/data/locations.json` or `assets/data/paths.json` directly — always query via WatMap Studio MCP (`inspect_building_connections`, `list_locations`, `list_paths`).

## Execution Sequence

1. **Preprocess PDFs (0 LLM tokens)**:
   ```bash
   python scripts/process_floorplan.py --building <BLDG> --input-dir "C:\Users\GRAPE\Downloads\floor-maps"
   ```
   Inspect every generated `raw_floorplans/<BLDG>/_work/grid_<floor>.png` with `read_file`. Re-run any sheet that retains a floating inset box with `--exclude-box "x1,y1,x2,y2"`.
2. **Register Flutter Assets**:
   Ensure `assets/floorplans/<BLDG>/` is listed under `flutter.assets` in `pubspec.yaml`.
3. **Fetch OSM Footprint & Georeference**:
   ```bash
   python scripts/fetch_building_footprint.py --building <BLDG>
   ```
   Fit `(px, py) -> (lat, lng)` from ≥2 outer OSM wall corners on each `grid_<floor>.png`, register via MCP `upsert_floor_plan`, and verify vertical shaft alignment via `pixel_to_latlng` (≤ 2.5m across floors).
4. **Audit External Connections**:
   Call `inspect_building_connections(building="<BLDG>")`. Preserve existing UUIDs for `<BLDG>-F1`, entrances (`-E*`), and portals (`-P*`). Fix any shared/mis-floored bridge or link portals revealed by the floor plan.
5. **Bulk Digitize Indoor Graph**:
   Read `(px, py)` from `grid_<floor>.png` and call `bulk_upsert_indoor_graph`:
   - Pass `corridor`, `hub`, `stairs`, `elevator`, `entrance`, `portal`, `washroom`, and `room` nodes using `px`/`py` (do not guess lat/lng).
   - Connect corridor spine (`INSIDE`), link entrances/portals/shafts, and link vertical shafts across consecutive floors (`STAIRS`, `ELEVATOR`).
   - Keep `auto_snap_rooms: true` so rooms orthogonally snap onto nearest same-floor corridor segments.
   - Pass old wall-cutting stub edges in `remove_path_ids`.
6. **Verify (Mandatory)**:
   - `run_diagnostics()` -> must return `total == 0`.
   - `find_route` & `find_route_locations` -> test whole-building, room-to-room cross-floor, and cross-building-to-room routes.
   - `python -m unittest tools/map_studio/test_studio.py -v` -> all pass.
   - `flutter analyze` and `flutter test` -> 0 issues, all pass.
