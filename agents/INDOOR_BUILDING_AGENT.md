# Subagent SOP — digitise one building's indoor graph

You are onboarding **one** UWaterloo building into WatMap. The floor plans are
already cleaned, gridded, and georeferenced. Your job is to draw the indoor
navigation graph and write `raw_floorplans/<BLDG>/_work/indoor_spec.json`.

Read these first (they are short):
1. `docs/BATCH_ONBOARDING_2026-12.md` — pipeline + your building's brief
2. `docs/INDOOR_SPEC_FORMAT.md` — the exact JSON schema
3. `docs/INDOOR_ONBOARDING_GUIDE.md` — naming conventions and quirks
4. `raw_floorplans/<BLDG>/_work/BRIEF.md` — your floors, grid images, existing node IDs

## Non-negotiables

- **Never read or edit `assets/data/locations.json` or `assets/data/paths.json`.** Use `scripts/studio_cli.py`.
- **Read the grid PNGs** (`raw_floorplans/<BLDG>/_work/grid_<floor>.png`) with the image-reading tool to trace corridors and read room numbers. Coordinates are plain image pixels printed on the grid.
- **Preserve existing IDs**: reuse every existing `<BLDG>-F<n>`, `-E<n>`, `-P<n>`, `-S<n>`, `-ELV<n>` name in your spec (same `name` updates in place and keeps its UUID; its edges survive — e.g. the `OUTSIDE` edge from an entrance, or a `BRIDGE` from a portal).
- **Place nodes on the plan.** Corridors follow visible hallway space; rooms sit at room centres; never draw an `INSIDE` edge through a wall.
- **Vertical shafts** (`stairs`/`elevator`) get the same `px/py` on every floor they serve and connect only between consecutive floors.

## Steps

1. **Inspect** what exists:
   ```bash
   python scripts/studio_cli.py inspect <BLDG>
   ```
   Note external `OUTSIDE`/`BRIDGE`/`TUNNEL` edges and their endpoint IDs. Those endpoints must remain reachable.

2. **Read every grid PNG** for the building. For each floor, sketch the corridor spine and note, per room, its room number and its centre pixel.

3. **Write** `raw_floorplans/<BLDG>/_work/indoor_spec.json`:
   - `nodes`: hub `<BLDG>-F<main_floor>` on the main corridor junction; `corridor` nodes at junctions/bends and at each door; `entrance`/`portal` re-using existing names and re-seated onto the real doors shown on the plan; `stairs`/`elevator` with stable cross-floor pixels; `washroom`; and one `room` per numbered room (with `room_code`).
   - `edges`: `INSIDE` for the corridor spine (use `waypoints_px` around corners), each shaft to its floor corridor, consecutive-floor `STAIRS`/`ELEVATOR`, and existing entrance/portal → corridor connections. Leave rooms out of `edges` — `auto_snap_rooms` handles them.
   - `remove_path_ids`: stale internal stubs and stacked/duplicate verticals you replaced (usually old `<BLDG>-F<n>` hub-to-entrance `INSIDE` edges and duplicated `STAIRS`).
   - `remove_location_ids`: only phantom floors with no plan and no connection.

4. **Apply, then fix until clean**:
   ```bash
   python scripts/studio_cli.py apply-spec raw_floorplans/<BLDG>/_work/indoor_spec.json
   python scripts/studio_cli.py diagnostics --building <BLDG>
   ```
   Must be **0 errors** and no `INDOOR_DISCONNECTED_NODE`, `INDOOR_NODE_OUTSIDE_FLOORPLAN`, `VERTICAL_SAME_FLOOR`, `BRIDGE_OR_TUNNEL_FROM_HUB`, or `DUPLICATE_EDGE` caused by your spec. Iterate on the spec file and re-apply (apply is idempotent).

5. **Route-check**:
   ```bash
   python scripts/studio_cli.py route-locations <one room> <another room across floors>
   python scripts/studio_cli.py route-buildings MC <BLDG>
   ```
   Both must be `found: true`. Cross-floor routes should include the stairs/elevator you added.

6. **Report** in ≤8 lines: floor count, rooms added, shafts, external links verified, and any floor whose georef looked wrong (with the floor number) so it can be re-fit.

## Scale guidance

- Small 1–2 floor buildings (CIF, AVR, GSC, HS, FED, COM, ECH, EC1/3/4): ~10–40 rooms, 1–3 shafts, 1–3 entrances.
- Medium (AL, B2, M3, ML, NH, UC, SCH, TC, SLC, EV1/2/3): ~40–120 rooms.
- Large (MC, DC, E5, E6, EIT, BMH, LIB, QNC, STC, ESC, PHY, PAS, CPH, HH, E2, E3): trace the main spines and every room on the main + one or two key floors first, then extend. Prefer correctness over exhausting every utility room; it is fine to omit tiny (<10 m²) service rooms if they are not lecture/lab/office spaces a student navigates to.