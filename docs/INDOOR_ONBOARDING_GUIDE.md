# WatMap Indoor Floor-Plan & Navigation Onboarding Guide

This guide is the standard operating procedure (SOP) for onboarding any UWaterloo building's indoor floor plans and room-level navigation graph into WatMap using **WatMap Studio MCP** and the deterministic preprocessing scripts.

> **Why this workflow exists**: `assets/data/locations.json` and `assets/data/paths.json` contain thousands of lines. Reading or editing them directly wastes context tokens and risks graph corruption. Always use the **pixel-coordinate + WatMap Studio MCP** pipeline below.

---

## 0. Minimal Files for Agents to Read (Strict Token Budget)

**DO read (small, targeted):**
- This guide: `docs/INDOOR_ONBOARDING_GUIDE.md`
- Processed work artifacts for your target building `<BLDG>`:
  - `raw_floorplans/<BLDG>/_work/manifest.json`
  - `raw_floorplans/<BLDG>/_work/grid_<floor>.png` (visual inspection via `read_file`)
- Only if debugging schema/tool arguments: `tools/map_studio/mcp_core.py` or `assets/data/floor_plans.json` (only the target building's entries)

**DO NOT read directly:**
- `assets/data/locations.json` (use `inspect_building_connections` or `list_locations(building=...)` via MCP)
- `assets/data/paths.json` (use `inspect_building_connections` or `list_paths(building=...)` via MCP)
- Unrelated Flutter UI files unless modifying app behavior

---

## 1. Naming & Schema Conventions

| Entity / Role | Naming Pattern | `kind` | `room_code` | Notes |
| :--- | :--- | :--- | :--- | :--- |
| Floor main hub | `<BLDG>-F<floor>` | `"hub"` | `null` | Place on the central corridor of each floor (`B1-F1` is the building's main-floor entry hub) |
| Corridor junction | `<BLDG>-F<floor>-C<n>` | `"corridor"` | `null` | Main hallway intersections & bends |
| Room / Lecture hall | `<BLDG>-F<floor>-R<code_upper>` | `"room"` | `"168"`, `"271L"` | Auto-snapped onto nearest same-floor corridor edge |
| Stairwell | `<BLDG>-F<floor>-S<n>` | `"stairs"` | `null` | Align `(px, py)` vertically across floors; connect with `STAIRS` |
| Elevator | `<BLDG>-F<floor>-ELV<n>` | `"elevator"` | `null` | Align `(px, py)` vertically across floors; connect with `ELEVATOR` |
| Washroom | `<BLDG>-F<floor>-W<n>` | `"washroom"` | `null` | Auto-snapped to nearest corridor |
| Exterior entrance | `<BLDG>-F<floor>-E<n>` | `"entrance"` | `null` | Preserve existing IDs! Connects to `OUTSIDE` OSM nodes |
| Bridge/tunnel/link portal | `<BLDG>-F<floor>-P<n>` | `"portal"` | `null` | Preserve existing IDs or split shared portals cleanly |

**Floor number convention**:
- Basement (`*_B1.pdf`): `floor = 0`, `floor_label = "B"` (or `"G"` for ground `*_G.pdf` / `*_00.pdf`)
- Sub-basement (`*_B2.pdf`): `floor = -1`, `floor_label = "B2"`
- Above-ground (`*_01.pdf`, `*_02.pdf`, ...): `floor = 1, 2, ...`, `floor_label = "1F", "2F", ...`

**Vertical edge rule**:
- Only create `STAIRS` and `ELEVATOR` edges between consecutive floors where the shaft actually stops (e.g., `S1` on `F1 <-> F2 <-> F3`). Never stack duplicate `STAIRS` edges between the same pair of nodes.
- Never set `building_id` on `INSIDE` / `BRIDGE` / `TUNNEL` / `OUTSIDE` paths (only `STAIRS` and `ELEVATOR` set `building_id`, which `bulk_upsert_indoor_graph` handles automatically).

---

## 2. Step-by-Step Onboarding Workflow (6 Steps)

### Step 1: Clean Official CAD PDFs & Generate Pixel Grids

Run `scripts/process_floorplan.py` against the source PDF folder (default source on this machine: `C:\Users\GRAPE\Downloads\floor-maps`):

```bash
python scripts/process_floorplan.py --building <BLDG> --input-dir "C:\Users\GRAPE\Downloads\floor-maps"
```

Outputs:
- `assets/floorplans/<BLDG>/<floor>.webp` (transparent exterior, soft `#F6F8FA` interior, crisp dark lines)
- `raw_floorplans/<BLDG>/_work/grid_<floor>.png` (labeled 100px pixel coordinate grid)
- `raw_floorplans/<BLDG>/_work/manifest.json` (`image_width`, `image_height`, `image_asset`, `floor_label`)

**Inspect every `grid_<floor>.png` with `read_file`**:
- Verify no site key-map, title block, legend, or floating inset box survived.
- If a floating inset box (like `B1_01.pdf`'s Aquarium inset) remains, re-run that single PDF with normalized `--exclude-box "x1,y1,x2,y2"` (`0..1` page coordinates):
  ```bash
  python scripts/process_floorplan.py --building <BLDG> --file "<path/to/BLDG_01.pdf>" --floor 1 --label 1F --exclude-box "0.48,0.18,0.82,0.48"
  ```

### Step 2: Register Asset Folder in `pubspec.yaml`

Flutter does **not** recursively bundle subdirectories. Add the building's asset folder to `pubspec.yaml` under `flutter.assets`:

```yaml
    - assets/floorplans/<BLDG>/
```

### Step 3: Georeference Each Floor (`floor_plans.json`)

1. Fetch the building's OSM outer polygon:
   ```bash
   python scripts/fetch_building_footprint.py --building <BLDG>
   ```
2. Pick at least 2 (ideally 3–4) unambiguous outer architectural corners from the OSM polygon (e.g. `P_NW_TOP`, `P_NE_MAIN`) and locate their exact `(px, py)` pixel coordinates on `grid_<floor>.png`.
3. Compute the rigid similarity or affine fit mapping `(0, 0)`, `(0, H)`, `(W, H)` to `(top_left, bottom_left, bottom_right)`, OR calibrate visually in WatMap Studio (`Floor Plans` mode -> drag `TL`, `BL`, `BR` handles onto the OSM outline -> `Save Corners`).
4. Save via MCP `upsert_floor_plan` (or `MapStudioStore.upsert_floor_plan`).
5. **Cross-check alignment**:
   - Call `pixel_to_latlng` on the elevator/stair shafts across all floors — they should agree within **≤ 2.5 m**.
   - Confirm bridges/tunnels/entrances on the floor plan align with neighboring buildings and `OSM` footpath doors.

### Step 4: Audit Existing Graph Connections (`inspect_building_connections`)

Call MCP `inspect_building_connections(building="<BLDG>")` (never read `locations.json` directly):
- Record all `external_paths` (`OUTSIDE`, `BRIDGE`, `TUNNEL`, cross-building `INSIDE`).
- Record existing node IDs (`<BLDG>-F1`, `<BLDG>-F1-E1`, `<BLDG>-F2-P1`, etc.) so you **preserve their UUIDs** when repositioning them onto exact floor-plan doors/corridors.
- **Verify against the floor plan**: Look at the building plan's bridge/link/door arrows (`LINK AT LEVEL 2`, `BIOLOGY 2`, `STC`, `QNC`, etc.):
  - If two neighboring buildings previously shared a single wrong-floor or wrong-side portal (e.g., on `B1`, `B2-F2-P2` was wired to `B1-F2-P1` at the north ESC bridge instead of the south-west B2 link), create the proper portal (`B1-F2-P2`) at the true doorway and update the external `INSIDE`/`BRIDGE`/`TUNNEL` edge with `update_path`.
  - List all old wall-cutting internal stub edges (`<BLDG>-F1 <-> <BLDG>-F1-E1`, old stacked hub `STAIRS`) in `remove_path_ids`, and unused phantom floors (e.g. `<BLDG>-F0` if the building has no basement plan/connections) in `remove_location_ids`.

### Step 5: Digitize Corridors, Shafts & Rooms via `bulk_upsert_indoor_graph`

Read `(px, py)` directly off `grid_<floor>.png` and submit one floor (or the entire building) in a single `bulk_upsert_indoor_graph` call:
- **Corridors (`kind: "corridor"`)**: Trace the centerlines of every main hallway and lobby, including legs to every exterior door (`entrance`), inter-building `portal`, stair, and elevator. Use `waypoints_px` when a corridor bends around a corner instead of adding unnecessary nodes.
- **Hub (`kind: "hub"`)**: Update `<BLDG>-F<main_floor>`'s coordinates to sit right on the main corridor junction (and connect it into the corridor!).
- **Vertical shafts (`kind: "stairs"` / `"elevator"`)**: Place on each floor the shaft serves, connect each to its floor's corridor (`INSIDE`), and connect consecutive floors (`STAIRS` / `ELEVATOR`).
- **Rooms & Washrooms (`kind: "room"`, `room_code: "..."` / `kind: "washroom"`)**: Place each at the center of the room on `grid_<floor>.png`. Leave `auto_snap_rooms: true` (default) so `bulk_upsert_indoor_graph` automatically orthogonally projects each room onto the nearest same-floor corridor segment (`INSIDE`), splitting the corridor cleanly at a `TAP` node! Only add explicit room-to-corridor edges when a room (like a corner lecture hall) opens onto a specific side hallway.

### Step 6: Mandatory Verification & Quality Gates

Every building onboarding **must pass all 4 checks** before completion:

1. **Zero Diagnostics**:
   Run MCP `run_diagnostics()` -> `total` MUST be `0` (`0` errors, `0` warnings, `0` info).
   - Check specifically for `INDOOR_DISCONNECTED_NODE`, `INDOOR_NODE_OUTSIDE_FLOORPLAN`, `VERTICAL_SAME_FLOOR`, `BRIDGE_OR_TUNNEL_FROM_HUB`, `DUPLICATE_EDGE`.
2. **Route Verification** (via MCP `find_route` and `find_route_locations`):
   - Same-building cross-floor room-to-room (e.g., `B1 168 -> B1 370`, verifying stairs/elevator steps and non-wall-cutting corridor geometry).
   - Cross-building to indoor room via bridge/tunnel (e.g., `MC -> B1 271`, `ESC -> B1 271`).
   - Existing whole-building regression routes (e.g., `QNC -> B1` snowy: `found=true`, `route_issues=[]`).
3. **Python Studio Tests**:
   ```bash
   python -m unittest tools/map_studio/test_studio.py -v
   ```
4. **Flutter Static Analysis & Tests**:
   ```bash
   flutter analyze
   flutter test
   ```

---

## 3. UWaterloo Building Quirks Cheat-Sheet

| Quirk | Examples | How to Handle |
| :--- | :--- | :--- |
| **Floating detail inset boxes** | `B1_01.pdf` ("Aquarium Room Lower Level") | Use `--exclude-box "x1,y1,x2,y2"` in `process_floorplan.py` |
| **Multi-wing gray CAD walls** | `B1_02.pdf` hex wing, `B1_03.pdf` east wing | Script auto-merges adjacent wings; verify in `grid_<floor>.png` |
| **Sloped / non-1F main entrance** | `MC` (2F main, 1F semi-basement), `RCH` | Respect `building.main_floor`; label `0` as `B` or `G` |
| **Shared wrong-side portals** | `B1` (`B2` link shared north `ESC` node) | Split into separate `-P1` (north) and `-P2` (south-west) portals and update `external_paths` |
| **Lecture halls spanning 2 floors** | `B1` `271 LOWER` (1F) & `271` (2F) | Name 1F lower entry `271L` (`floor: 1`) and 2F main entry `271` (`floor: 2`) |
| **Open-to-below atriums** | `B1` `177 OPEN TO BELOW`, `QNC`, `E7` | Keep room/label on floor plan, route corridors strictly around the perimeter |
| **Mezzanines (`*_MEZ.pdf`)** | `E3_02_MEZ.pdf` | Only digitize if major rooms/links exist; otherwise use integer floor or skip |

---

## 4. Worked Reference Example: `B1` (Biology 1)

- **Source PDFs**: `B1_01.pdf` (1F, excluded Aquarium inset via `--exclude-box "0.48,0.18,0.82,0.48"`), `B1_02.pdf` (2F), `B1_03.pdf` (3F).
- **Cleaned Assets**: `assets/floorplans/B1/{1,2,3}.webp` (`143 KB`, `151 KB`, `127 KB`).
- **Georeferencing**: Anchored on OSM `WAY 43250632` (`P_NW_TOP`, `P_NE_MAIN`), yielding `< 1m` elevator alignment across 1F–3F and `< 2.3m` stair alignment.
- **Portal Fixes Discovered from Floor Plans**: Separated `B1-F2-P1` (north `ESC` bridge) from `B1-F2-P2` (south-west `B2` link), and `B1-F3-P1` (north `ESC` bridge) from `B1-F3-P2` (south-west `B2` link).
- **Result**: `170` new indoor locations (`corridor`, `room`, `stairs`, `elevator`, `washroom`, `portal`), `77` rooms/washrooms auto-snapped cleanly onto orthogonal corridor `TAP` nodes, `0` diagnostics, `QNC -> B1` & `ESC -> B1 271` & `B1 168 -> B1 370` all passing.
