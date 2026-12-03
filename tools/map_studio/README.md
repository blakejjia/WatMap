# WatMap Studio

Zero-dependency visual campus graph editor, WatMap route/diagnostic inspector, and MCP server built directly on top of `assets/data/*.json`.

## Features

- **Same repository, same data, same routing rules**: Reads and atomically writes `assets/data/buildings.json`, `locations.json`, and `paths.json` using WatMap's exact A* weights (`STAIRS_COST = 30`, `OUTSIDE_COST_MULTIPLIER = 4`, `WALK_SPEED = 1.5 m/s`, `snowy` vs `sunny`).
- **Live SSE visualization**: Any edit from an AI agent (via MCP or direct JSON edits on disk) automatically updates open browser tabs in real time and re-renders active routes.
- **Built-in Diagnostics**: Automatically flags `BRIDGE_OR_TUNNEL_FROM_HUB`, `DUPLICATE_EDGE` (bidirectional `STAIRS`), `COST_GEOMETRY_MISMATCH`, `BYPASS_HUB_BOTTLENECK`, `BADGE_BELOW_THRESHOLD` (`< 15m`), `NULL_NODE_NON_OUTSIDE`, broken references, and disconnected buildings.
- **Interactive Editing**: Drag path waypoints, insert/remove vertices, add new location nodes or paths, split a bridge/tunnel path into `INSIDE + BRIDGE/TUNNEL + INSIDE` at building edge portals, and undo changes.
- **Dual MCP Transports**:
  - **Streamable HTTP MCP** built into `server.py` at `http://127.0.0.1:8765/mcp`
  - **Stdio MCP** via `tools/map_studio/mcp_server.py` (syncs live UI previews to `server.py`)

## Quick Start

Start the live Web Studio + HTTP MCP server:

```bash
python tools/map_studio/server.py --port 8765
```

Open `http://127.0.0.1:8765` in your browser.

### Connect an MCP Client

**Streamable HTTP (while `server.py` is running):**

```json
{
  "mcpServers": {
    "watmap-studio": {
      "url": "http://127.0.0.1:8765/mcp"
    }
  }
}
```

**Stdio (auto-started by your AI client):**

```json
{
  "mcpServers": {
    "watmap-studio": {
      "command": "python",
      "args": [
        "tools/map_studio/mcp_server.py",
        "--studio-url",
        "http://127.0.0.1:8765"
      ]
    }
  }
}
```

## Available MCP Tools

| Tool | Purpose |
| :--- | :--- |
| `get_map_summary` | Counts of buildings, locations, paths, path types, undo depth |
| `list_buildings` | List/search buildings |
| `list_locations` | Filter locations by building, floor, null-building, or query |
| `list_paths` / `get_path` | Inspect paths, endpoints, waypoints, and lengths |
| `find_route` | Exact WatMap A* route (`snowy`/`sunny`) + route issues (live-previews in Studio) |
| `run_diagnostics` | Full graph & cartography issue scan |
| `add_location` / `update_location` / `delete_location` | Manage nodes / edge portals / outdoor junctions |
| `add_path` / `update_path` / `delete_path` | Create, retype, or reshape path polylines |
| `split_path` | Split a path at 1–2 points into portal nodes + chained sub-paths |
| `deduplicate_paths` | Detect/clean duplicate undirected edges (e.g. redundant `STAIRS`) |
| `preview_in_studio` | Focus browser on a route, path, location, or coordinates |
| `undo_last_change` | Revert the latest mutation |

## Tests

```bash
python -m unittest tools/map_studio/test_studio.py -v
```
