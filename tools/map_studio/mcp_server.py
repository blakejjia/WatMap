#!/usr/bin/env python3
"""Stdio MCP server entrypoint for WatMap Studio.

Usage:
    python tools/map_studio/mcp_server.py
    python tools/map_studio/mcp_server.py --studio-url http://127.0.0.1:8765
"""

from __future__ import annotations

import argparse
import json
import sys
import threading
import urllib.request
from pathlib import Path
from typing import Any

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    from tools.map_studio.mcp_core import MCPDispatcher
    from tools.map_studio.store import MapStudioStore
else:
    from .mcp_core import MCPDispatcher
    from .store import MapStudioStore


def _post_ui_event(studio_url: str, event_type: str, payload: dict[str, Any]) -> None:
    if not studio_url:
        return
    url = studio_url.rstrip("/") + "/api/ui-event"
    body = json.dumps({"type": event_type, "payload": payload}).encode("utf-8")

    def _send() -> None:
        req = urllib.request.Request(
            url,
            data=body,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=0.35):
                pass
        except Exception:
            pass

    threading.Thread(target=_send, daemon=True).start()


def main() -> None:
    parser = argparse.ArgumentParser(description="WatMap Studio stdio MCP server")
    parser.add_argument("--data-dir", type=str, default=None, help="Path to WatMap JSON data dir")
    parser.add_argument(
        "--studio-url",
        type=str,
        default="http://127.0.0.1:8765",
        help="Running Map Studio HTTP URL for live preview sync",
    )
    args = parser.parse_args()

    store = MapStudioStore(data_dir=args.data_dir)
    dispatcher = MCPDispatcher(
        store,
        on_event=lambda et, pl: _post_ui_event(args.studio_url, et, pl),
    )

    sys.stderr.write(f"[watmap-mcp] Ready (data_dir={store.data_dir})\n")
    sys.stderr.flush()

    for raw_line in sys.stdin:
        line = raw_line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except json.JSONDecodeError as exc:
            err = {
                "jsonrpc": "2.0",
                "id": None,
                "error": {"code": -32700, "message": f"Parse error: {exc}"},
            }
            sys.stdout.write(json.dumps(err, ensure_ascii=False) + "\n")
            sys.stdout.flush()
            continue

        resp = dispatcher.handle_message(msg)
        if resp is not None:
            sys.stdout.write(json.dumps(resp, ensure_ascii=False) + "\n")
            sys.stdout.flush()


if __name__ == "__main__":
    main()
