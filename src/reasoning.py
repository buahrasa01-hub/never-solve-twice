"""Reasoning backends: deterministic stand-in (default) or a real LLM.

The benchmark must reproduce offline at zero API cost, so the default
backend is a scripted playbook. A real model plugs in through any
OpenAI-compatible chat-completions endpoint — including a fully local,
free one (Ollama / llama.cpp server / LM Studio) — activated purely by
environment, never by a key baked into code:

  # Local, free (Ollama):  ollama pull qwen2.5:3b && ollama serve
  LLM_BASE_URL=http://127.0.0.1:11434/v1 LLM_MODEL=qwen2.5:3b \
      python3 src/demo.py --llm

  # Any hosted OpenAI-compatible provider (your own key, if you have one):
  LLM_BASE_URL=https://<provider>/v1 LLM_API_KEY=<your key> \
  LLM_MODEL=<model> python3 src/demo.py --llm

If the endpoint is unreachable or returns unparseable output, the agent
falls back to the deterministic backend and says so in the result, so a
demo never dies on stage. Token accounting uses the provider's reported
usage when present, otherwise the disclosed ~4 chars/token estimate.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
from dataclasses import dataclass

from memory import estimate_tokens

SYSTEM_PROMPT = (
    "You are a senior support engineer. Diagnose the ticket step by step, "
    "then give one verified fix. Reply with ONLY a JSON object: "
    '{"steps": ["diagnostic step", ...], "fix": "the fix"} '
    "with 3-5 steps. No markdown, no extra text."
)


@dataclass
class Solution:
    steps: list
    fix: str
    tokens_in: int
    tokens_out: int
    backend: str


class DeterministicReasoning:
    """Scripted playbook: reproducible offline, zero cost, honest label."""

    name = "deterministic playbook (offline stand-in)"

    def __init__(self, playbook, context_stuffing, match_signature):
        self.playbook = playbook
        self.context_stuffing = context_stuffing
        self.match_signature = match_signature

    def solve(self, ticket: str) -> Solution:
        signature = self.match_signature(ticket)
        steps, fix = self.playbook[signature]
        reasoning = "\n".join(
            f"Step {i + 1}: {s}. Evidence checked, hypothesis updated."
            for i, s in enumerate(steps))
        return Solution(
            steps=list(steps), fix=fix,
            tokens_in=estimate_tokens(self.context_stuffing)
            + estimate_tokens(ticket),
            tokens_out=estimate_tokens(reasoning) + estimate_tokens(fix),
            backend=self.name)


class LLMReasoning:
    """Real model over an OpenAI-compatible /chat/completions endpoint."""

    def __init__(self, base_url: str, model: str, api_key: str = "",
                 transport=None, timeout: float = 120.0):
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.api_key = api_key
        self._transport = transport  # injectable for tests
        self.timeout = timeout
        self.name = f"LLM {model} @ {self.base_url}"

    @classmethod
    def from_env(cls) -> "LLMReasoning | None":
        base = os.environ.get("LLM_BASE_URL")
        model = os.environ.get("LLM_MODEL")
        if not base or not model:
            return None
        return cls(base, model, os.environ.get("LLM_API_KEY", ""))

    def _post(self, payload: dict) -> dict:
        if self._transport is not None:
            return self._transport(payload)
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        req = urllib.request.Request(
            f"{self.base_url}/chat/completions",
            data=json.dumps(payload).encode(), headers=headers)
        with urllib.request.urlopen(req, timeout=self.timeout) as resp:
            return json.loads(resp.read().decode())

    def solve(self, ticket: str) -> Solution:
        payload = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": f"Support ticket: {ticket}"},
            ],
            "temperature": 0,
        }
        reply = self._post(payload)
        text = reply["choices"][0]["message"]["content"]
        parsed = _parse_solution(text)
        usage = reply.get("usage") or {}
        return Solution(
            steps=parsed["steps"], fix=parsed["fix"],
            tokens_in=usage.get("prompt_tokens")
            or estimate_tokens(SYSTEM_PROMPT + ticket),
            tokens_out=usage.get("completion_tokens")
            or estimate_tokens(text),
            backend=self.name)


class HelperLLMReasoning(LLMReasoning):
    """Real LLM via a local helper CLI that owns the credential.

    For providers whose key must never enter this repo or its env (e.g. a
    Groq key held in a secure vault), point LLM_HELPER at a command that
    accepts `chat --model M --system S --user U --temperature 0` and
    prints an OpenAI-shaped chat-completion JSON (with usage) on stdout.
    """

    def __init__(self, helper: str, model: str, transport=None):
        super().__init__(f"helper:{helper}", model, transport=transport)
        self.helper = helper
        self.name = f"LLM {model} via helper"

    @classmethod
    def from_env(cls) -> "HelperLLMReasoning | None":
        helper, model = os.environ.get("LLM_HELPER"), os.environ.get("LLM_MODEL")
        return cls(helper, model) if helper and model else None

    def _post(self, payload: dict) -> dict:
        if self._transport is not None:
            return self._transport(payload)
        msgs = {m["role"]: m["content"] for m in payload["messages"]}
        pace = float(os.environ.get("LLM_PACE_SECONDS", "0"))
        if pace:
            time.sleep(pace)  # free-tier rate limits: spread the calls
        cmd = [sys.executable, self.helper, "chat", "--model", self.model,
               "--system", msgs.get("system", ""), "--user", msgs.get("user", ""),
               "--temperature", "0"]
        for attempt in (1, 2):
            out = subprocess.run(cmd, capture_output=True, text=True,
                                 timeout=self.timeout)
            if out.returncode == 0:
                return json.loads(out.stdout)
            if attempt == 1:
                time.sleep(30)  # likely a per-minute limit; one retry
        raise RuntimeError(
            f"helper failed rc={out.returncode}: {out.stderr.strip()[:200]}")


class FallbackReasoning:
    """Try the real LLM; on any failure use the deterministic backend."""

    def __init__(self, primary, fallback):
        self.primary = primary
        self.fallback = fallback
        self.name = f"{primary.name} (fallback: {fallback.name})"
        self.last_error: str | None = None

    def solve(self, ticket: str) -> Solution:
        try:
            return self.primary.solve(ticket)
        except Exception as exc:  # network, HTTP, bad JSON — demo must go on
            self.last_error = f"{type(exc).__name__}: {exc}"
            sol = self.fallback.solve(ticket)
            sol.backend = f"{self.fallback.name} [LLM failed: {self.last_error}]"
            return sol


def _parse_solution(text: str) -> dict:
    """Extract {steps, fix} from a model reply, tolerating code fences."""
    cleaned = text.strip()
    if cleaned.startswith("```"):
        cleaned = cleaned.strip("`")
        if cleaned.lower().startswith("json"):
            cleaned = cleaned[4:]
    start, end = cleaned.find("{"), cleaned.rfind("}")
    if start < 0 or end <= start:
        raise ValueError(f"no JSON object in model reply: {text[:120]!r}")
    data = json.loads(cleaned[start:end + 1])
    steps = [str(s) for s in data["steps"] if str(s).strip()]
    fix = str(data["fix"]).strip()
    if not steps or not fix:
        raise ValueError("model reply missing steps or fix")
    return {"steps": steps, "fix": fix}
