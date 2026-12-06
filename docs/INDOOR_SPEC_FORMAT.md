# Indoor Spec Format (`indoor_spec.json`)

Every building onboarding produces one JSON file:

```
raw_floorplans/<BLDG>/_work/indoor_spec.json
```

Apply it with:

```bash
python scripts/studio_cli.py apply-spec raw_floorplans/<BLDG>/_work/indoor_spec.json
python scripts/studio_cli.py diagnostics --building <BLDG>     # must be 0 errors
```

`apply-spec` calls `MapStudioStore.bulk_upsert_indoor_graph`, which is atomic:
on any error nothing is written.

## Schema

```jsonc
{
  "building": "AL",
  "auto_snap_rooms": true,
  "remove_path_ids": ["<uuid>", ...],       // old wall-cutting stubs / stacked STAIRS
  "remove_location_ids": ["<uuid>", ...],   // phantom floors with no plan/connection
  "nodes": [
    {
      "name": "AL-F1",                      // or "AL-F1-R105" for rooms
      "floor": 1,
      "kind": "hub",                        // hub|corridor|room|stairs|elevator|entrance|portal|washroom
      "room_code": "105",                   // rooms/washrooms only
      "px": 1200, "py": 880                 // pixel coords read off grid_<floor>.png
    }
  ],
  "edges": [
    {
      "loc_a": "AL-F1",                     // name, or an "id" from nodes[]
      "loc_b": "AL-F1-C1",
      "path_type": "INSIDE",                // INSIDE|STAIRS|ELEVATOR|BRIDGE|TUNNEL|OUTSIDE|BRIEFLY_OUTSIDE
      "floor": 1,                           // floor of waypoints_px (ignored for STAIRS/ELEVATOR)
      "waypoints_px": [[1300, 900], [1400, 900]]   // optional; corridor bends only
    }
  ]
}
```

Alternatives to `px`/`py`: give `lat`/`lng` directly (rare; only when you have a
verified coordinate). Never mix both for a single node.

## Rules that matter

- **Preserve existing IDs.** Any node whose `name` equals an existing location
  updates it in place; its UUID survives. This is how entrance/portal nodes get
  re-seated onto the real door without breaking `OUTSIDE`/`BRIDGE` edges.
- **Vertical shafts only between consecutive floors.** `S1` on F1↔F2↔F3: two
  `STAIRS` edges, and the shaft nodes share the same `px/py` across all floors.
- **Never set `building_id` on edges.** `bulk_upsert_indoor_graph` sets it only
  for `STAIRS`/`ELEVATOR`.
- **Rooms**: one node per room at the room's centre on the plan; leave
  `auto_snap_rooms: true`. The store projects each room orthogonally onto the
  nearest same-floor `INSIDE` corridor edge and splits it at a `TAP` node.
- **Hub**: `<BLDG>-F<main_floor>` must sit on the main corridor junction and be
  edge-connected; `find_route` starts/ends at it.
- **Corridor waypoints**: use `waypoints_px` to bend around corners rather than
  adding a node per bend; add real `corridor` nodes only at junctions and legs.
- **Don't cut through walls.** Corridor legs must follow visible hallway space;
  never draw an `INSIDE` edge straight across a room or exterior wall.

## Verification checklist

Run from the repo root, after `apply-spec`:

```bash
python scripts/studio_cli.py diagnostics --building <BLDG>          # errors must be 0
python scripts/studio_cli.py route-locations <A-F1-R101> <B-F2-R202>
python scripts/studio_cli.py route-buildings MC <BLDG>
python scripts/studio_cli.py route-buildings <BLDG> QNC
```

Diagnostics to check specifically:
`INDOOR_DISCONNECTED_NODE`, `INDOOR_NODE_OUTSIDE_FLOORPLAN`, `VERTICAL_SAME_FLOOR`,
`BRIDGE_OR_TUNNEL_FROM_HUB`, `DUPLICATE_EDGE`.