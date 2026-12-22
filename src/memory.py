"""Shared-memory layer with a Meko-shaped interface.

Meko (Yugabyte's context engine) exposes one MCP endpoint per deployment:
  - Meko Cloud : https://mcp.mekodata.ai/mcp   (Bearer key, prefix mko_tkn_)
  - Meko local : http://127.0.0.1:7777/mcp     (token from `meko token`)
Tool calls name a datapack; the core tools are datapack_list,
context_search and add_memory. This module mirrors that contract so the
prototype runs today against a local mock and swaps to real Meko by
setting MEKO_API_KEY (cloud) or MEKO_LOCAL_TOKEN (local binary) —
no code changes in the agents.
"""
from __future__ import annotations

import json
import math
import os
import re
import sqlite3
import time
import urllib.request
import uuid
from collections import Counter
from dataclasses import dataclass, field


def estimate_tokens(text: str) -> int:
    """Disclosed, deterministic token estimate (~4 chars/token)."""
    return max(1, math.ceil(len(text) / 4))


@dataclass
class Memory:
    datapack_id: str
    content: str
    kind: str = "solution"
    metadata: dict = field(default_factory=dict)
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])
    created_at: float = field(default_factory=time.time)
    score: float = 0.0


class LocalMekoMock:
    """Faithful local stand-in for Meko's MCP tool contract.

    Same tool names and shapes as the real endpoint; storage is SQLite
    with TF-IDF-ish cosine retrieval instead of Meko's vector+FTS index.
    """

    def __init__(self, db_path: str = ":memory:"):
        self.db = sqlite3.connect(db_path)
        self.db.execute(
            "CREATE TABLE IF NOT EXISTS memories "
            "(id TEXT, datapack_id TEXT, kind TEXT, content TEXT, metadata TEXT, created_at REAL)"
        )
        self.db.execute(
            "CREATE TABLE IF NOT EXISTS traces "
            "(id TEXT, datapack_id TEXT, agent TEXT, event TEXT, detail TEXT, created_at REAL)"
        )
        self.db.commit()

    # --- Meko-shaped tools -------------------------------------------------
    def datapack_list(self) -> list[dict]:
        rows = self.db.execute(
            "SELECT datapack_id, COUNT(*) FROM memories GROUP BY datapack_id"
        ).fetchall()
        return [{"id": r[0], "name": r[0], "memories": r[1]} for r in rows]

    def resolve_datapack(self, name: str, description: str = "") -> str:
        return name  # mock datapacks are created implicitly by name

    def add_memory(self, datapack_id: str, content: str, kind: str = "solution",
                   metadata: dict | None = None) -> dict:
        m = Memory(datapack_id, content, kind, metadata or {})
        self.db.execute(
            "INSERT INTO memories VALUES (?,?,?,?,?,?)",
            (m.id, m.datapack_id, m.kind, m.content, json.dumps(m.metadata), m.created_at),
        )
        self.db.commit()
        return {"id": m.id, "datapack_id": datapack_id, "stored": True}

    def context_search(self, datapack_id: str, query: str, limit: int = 3) -> list[dict]:
        rows = self.db.execute(
            "SELECT id, kind, content, metadata FROM memories WHERE datapack_id=?",
            (datapack_id,),
        ).fetchall()
        q = Counter(_tokens(query))
        scored = []
        for mid, kind, content, meta in rows:
            if kind == "trace":
                continue
            score = _cosine(q, Counter(_tokens(content)))
            if score > 0:
                scored.append({"id": mid, "kind": kind, "content": content,
                               "metadata": json.loads(meta), "score": round(score, 4)})
        scored.sort(key=lambda r: -r["score"])
        return scored[:limit]

    def add_trace(self, datapack_id: str, agent: str, event: str, detail: str) -> dict:
        tid = uuid.uuid4().hex[:12]
        self.db.execute("INSERT INTO traces VALUES (?,?,?,?,?,?)",
                        (tid, datapack_id, agent, event, detail, time.time()))
        self.db.commit()
        return {"id": tid}

    def traces(self, datapack_id: str) -> list[dict]:
        rows = self.db.execute(
            "SELECT agent, event, detail FROM traces WHERE datapack_id=? ORDER BY created_at",
            (datapack_id,),
        ).fetchall()
        return [{"agent": a, "event": e, "detail": d} for a, e, d in rows]


class RemoteMeko:
    """Real Meko over MCP (JSON-RPC 2.0, streamable HTTP).

    Activated by environment only; never used without the operator's own key:
      MEKO_API_KEY      -> https://mcp.mekodata.ai/mcp (Meko Cloud)
      MEKO_LOCAL_TOKEN  -> http://127.0.0.1:7777/mcp   (local `meko` binary)

    Wire contract per the official repo docs (yugabyte/meko,
    src/meko/docs/api.md, read 2026-12-22): the write tool is
    `memory_add` (the CLI's `add_memory` is an alias for it),
    `context_search` replies `{results: {knowledge_base, memory,
    conversation}, token_savings}`, `datapack_list` replies a bare array
    of `{datapack_id, datapack_name, ...}`, and most tools require a
    `conversation_id` plus an `agent_id`. Replies arrive as JSON text in
    the MCP result's content. This class normalizes all of that to the
    same shapes LocalMekoMock returns, so agents never change.
    Verified live 2026-12-22 against the local open-source server
    (built from github.com/yugabyte/meko @073f3bb, 127.0.0.1:7777):
    datapack_create/list, memory_add and context_search all work
    end-to-end; metadata (fix, solved_by) round-trips; paraphrase
    search scored 0.839. Meko Cloud still pending (datapack creation
    was failing server-side).
    """

    def __init__(self, endpoint: str, token: str, transport=None):
        self.endpoint = endpoint
        self.token = token
        self._id = 0
        self._transport = transport  # injectable for tests
        self.conversation_id = uuid.uuid4().hex
        self.agent_id = "never-solve-twice"

    @classmethod
    def from_env(cls) -> "RemoteMeko | None":
        if os.environ.get("MEKO_API_KEY"):
            return cls("https://mcp.mekodata.ai/mcp", os.environ["MEKO_API_KEY"])
        if os.environ.get("MEKO_LOCAL_TOKEN"):
            return cls("http://127.0.0.1:7777/mcp", os.environ["MEKO_LOCAL_TOKEN"])
        return None

    def _call(self, tool: str, arguments: dict):
        self._id += 1
        payload = {"jsonrpc": "2.0", "id": self._id, "method": "tools/call",
                   "params": {"name": tool, "arguments": arguments}}
        if self._transport is not None:
            raw = self._transport(payload)
        else:
            req = urllib.request.Request(
                self.endpoint, data=json.dumps(payload).encode(), headers={
                    "Content-Type": "application/json",
                    "Accept": "application/json, text/event-stream",
                    "Authorization": f"Bearer {self.token}",
                    "User-Agent": "never-solve-twice/0.1",
                })
            with urllib.request.urlopen(req, timeout=30) as resp:
                raw = json.loads(resp.read().decode())
        return _unwrap_mcp_result(raw)

    def _args(self, datapack_id=None, **extra):
        args = {"conversation_id": self.conversation_id,
                "agent_id": self.agent_id, **extra}
        if datapack_id:
            args["datapack_id"] = datapack_id
        return args

    def datapack_list(self):
        # Live-verified 2026-12-22: without conversation/agent args the
        # local server returns an empty list even when datapacks exist.
        rows = self._call("datapack_list", self._args())
        if isinstance(rows, dict):
            rows = rows.get("datapacks", [])
        return [{"id": r.get("datapack_id", r.get("id")),
                 "name": r.get("datapack_name", r.get("name"))} for r in rows]

    def datapack_create(self, name: str, description: str = ""):
        return self._call("datapack_create", {
            "name": name, "description": description,
            "conversation_id": self.conversation_id, "agent_id": self.agent_id})

    def resolve_datapack(self, name: str, description: str = "") -> str:
        """Datapack id for `name`, creating the datapack if needed."""
        for dp in self.datapack_list():
            if dp["name"] == name:
                return dp["id"]
        created = self.datapack_create(name, description)
        return created["datapack_id"]

    def add_memory(self, datapack_id, content, kind="solution", metadata=None):
        return self._call("memory_add", self._args(
            datapack_id, messages=[{"role": "user", "content": content}],
            metadata={"kind": kind, **(metadata or {})}))

    def context_search(self, datapack_id, query, limit=3):
        # Over-fetch: the server's limit applies before our trace filter,
        # so limit=1 could return only a trace and look like a miss
        # (measured live: 13/40 reuse instead of 35/40).
        reply = self._call("context_search", self._args(
            datapack_id, query=query, limit=max(limit * 5, 10)))
        results = (reply or {}).get("results", {}) if isinstance(reply, dict) else {}
        hits = []
        for m in results.get("memory") or []:
            meta = m.get("metadata") or {}
            if isinstance(meta, str):
                try:
                    meta = json.loads(meta)
                except json.JSONDecodeError:
                    meta = {}
            if meta.get("kind") == "trace":
                continue  # decision traces are audit trail, not answers
            hits.append({
                "id": m.get("id"), "kind": meta.get("kind", "solution"),
                "content": m.get("memory") or m.get("content") or "",
                "metadata": meta,
                "score": m.get("score", m.get("raw_similarity_score", 0.0)),
            })
        hits.sort(key=lambda r: -(r["score"] or 0))
        return hits[:limit]

    def add_trace(self, datapack_id, agent, event, detail):
        # Decision traces ride along as memories of kind=trace; Meko also
        # records every tool call in its own call log / decision trace.
        return self.add_memory(datapack_id, f"[{agent}] {event}: {detail}",
                               kind="trace", metadata={"agent": agent, "event": event})


def _unwrap_mcp_result(raw):
    """MCP tools/call reply -> the tool's own JSON payload.

    Per repo docs the reply JSON is the text content, mirrored in
    structuredContent as {"result": <text>}; in-band errors arrive as
    {"error": code, "detail": text} with isError false.
    """
    if not isinstance(raw, dict):
        return raw
    result = raw.get("result", raw)
    if isinstance(result, dict):
        structured = result.get("structuredContent") or {}
        text = structured.get("result")
        if text is None:
            for item in result.get("content") or []:
                if item.get("type") == "text":
                    text = item.get("text")
                    break
        if isinstance(text, str):
            try:
                return json.loads(text)
            except json.JSONDecodeError:
                return text
        if text is not None:
            return text
    return result


def get_memory_backend(db_path: str = ":memory:"):
    """Real Meko when a key/token is present, local mock otherwise."""
    return RemoteMeko.from_env() or LocalMekoMock(db_path)


_STOP = set("the a an and or to of in on for with is are was i my me it this that".split())


def _tokens(text: str) -> list[str]:
    return [t for t in re.findall(r"[a-z0-9]+", text.lower()) if t not in _STOP and len(t) > 2]


def _cosine(a: Counter, b: Counter) -> float:
    if not a or not b:
        return 0.0
    dot = sum(a[t] * b.get(t, 0) for t in a)
    norm = math.sqrt(sum(v * v for v in a.values())) * math.sqrt(sum(v * v for v in b.values()))
    return dot / norm if norm else 0.0
