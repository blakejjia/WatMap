# WatMap Studio Workspace Plugin

Exposes the `watmap-studio` MCP server to AI agents working in this repository.

## Running the Live Studio + HTTP MCP Endpoint

```bash
python tools/map_studio/server.py --port 8765
```

- Web UI: `http://127.0.0.1:8765`
- Streamable HTTP MCP: `http://127.0.0.1:8765/mcp` (configured in `mcp_config.json`)

## Stdio Fallback

If you prefer an auto-spawned stdio MCP server instead of running `server.py` separately, replace the server entry in `mcp_config.json` with:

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
