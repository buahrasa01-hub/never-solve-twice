#!/usr/bin/env python3
"""Minimal MCP server (stdio, JSON-RPC 2.0) exposing the shared memory.

Lets any MCP client (Claude Code, Cursor, Codex...) call the same tools
Meko exposes — datapack_list, context_search, add_memory — against the
local mock, against the offline mock.
Point the client at a real Meko endpoint instead and the tool names stay identical.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from memory import LocalMekoMock

TOOLS = [
    {"name": "datapack_list", "description": "List datapacks and memory counts",
     "inputSchema": {"type": "object", "properties": {}}},
    {"name": "context_search", "description": "Search shared memory for relevant context",
     "inputSchema": {"type": "object", "required": ["datapack_id", "query"],
                     "properties": {"datapack_id": {"type": "string"},
                                    "query": {"type": "string"},
                                    "limit": {"type": "integer"}}}},
    {"name": "add_memory", "description": "Store a memory in a datapack",
     "inputSchema": {"type": "object", "required": ["datapack_id", "content"],
                     "properties": {"datapack_id": {"type": "string"},
                                    "content": {"type": "string"},
                                    "kind": {"type": "string"},
                                    "metadata": {"type": "object"}}}},
]


def main() -> None:
    mem = LocalMekoMock()
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        req = json.loads(line)
        method, rid = req.get("method"), req.get("id")
        if method == "initialize":
            result = {"protocolVersion": "2024-11-05",
                      "capabilities": {"tools": {}},
                      "serverInfo": {"name": "never-solve-twice", "version": "0.1"}}
        elif method == "tools/list":
            result = {"tools": TOOLS}
        elif method == "tools/call":
            name = req["params"]["name"]
            args = req["params"].get("arguments", {})
            out = getattr(mem, name)(**args)
            result = {"content": [{"type": "text", "text": json.dumps(out)}]}
        elif method == "notifications/initialized":
            continue
        else:
            result = {"error": f"unknown method {method}"}
        sys.stdout.write(json.dumps({"jsonrpc": "2.0", "id": rid, "result": result}) + "\n")
        sys.stdout.flush()


if __name__ == "__main__":
    main()
