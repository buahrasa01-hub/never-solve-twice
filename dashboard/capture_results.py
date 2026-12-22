#!/usr/bin/env python3
"""Capture measured demo+benchmark results into dashboard/results.json.

Runs the real agents against the configured backend (MEKO_LOCAL_TOKEN /
MEKO_API_KEY for real Meko, offline mock otherwise). With --llm and
LLM_BASE_URL/LLM_MODEL set, also captures the real-LLM benchmark with
provider-reported token usage.

    python3 dashboard/capture_results.py [--llm]
    python3 dashboard/generate.py
"""
from __future__ import annotations

import argparse
import datetime
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from agents import PARAPHRASES, PLAYBOOK, SupportAgent, default_reasoning
from memory import LocalMekoMock, RemoteMeko

HERE = Path(__file__).parent


def backend():
    return RemoteMeko.from_env() or LocalMekoMock()


def fresh_datapack(mem, tag):
    if isinstance(mem, RemoteMeko):
        return mem.resolve_datapack(
            f"contextcon-{tag}-{int(time.time())}",
            "Never Solve It Twice measured run (dummy data)")
    return mem.resolve_datapack("support-shared")


def run_demo(mem, reasoning):
    datapack = fresh_datapack(mem, "demo")
    a = SupportAgent("Agent-A (morning shift)", mem, datapack=datapack,
                     reasoning=reasoning)
    b = SupportAgent("Agent-B (night shift, fresh session)", mem,
                     datapack=datapack, reasoning=reasoning)
    c = SupportAgent("Agent-C (new hire, read-only memory)", mem,
                     datapack=datapack, reasoning=reasoning, read_only=True)
    t1 = "vpn drops every few minutes on hotel wifi"
    r1, r2 = a.handle(t1), b.handle(PARAPHRASES[t1])
    r3 = a.update_fix(
        t1,
        "Set MTU 1280, keepalive 10s, force WireGuard-over-HTTPS on hotel Wi-Fi.",
        "TCP 443 fallback deprecated by network policy 2026-12",
        steps=["Deprecation notice received", "Re-verified on hotel Wi-Fi"])
    r4 = c.handle(PARAPHRASES[t1])
    return {
        "first": {"ticket": t1, "tokens": r1.tokens, "steps": r1.steps,
                  "fix": r1.fix, "citation": r1.citation},
        "second": {"ticket": PARAPHRASES[t1], "tokens": r2.tokens,
                   "steps": r2.steps, "fix": r2.fix,
                   "score": round(r2.memory_score, 4),
                   "citation": r2.citation},
        "update": {"version": r3.version, "fix": r3.fix,
                   "citation": r3.citation},
        "third": {"ticket": PARAPHRASES[t1], "tokens": r4.tokens,
                  "steps": r4.steps, "fix": r4.fix, "version": r4.version,
                  "score": round(r4.memory_score, 4),
                  "citation": r4.citation, "source": r4.source},
    }


def run_bench(mem, reasoning, rounds=4):
    tickets = list(PLAYBOOK) + list(PARAPHRASES.values())
    workload = tickets * rounds
    base_agents = [SupportAgent(f"base-{i}", None, reasoning=reasoning)
                   for i in range(2)]
    base = [base_agents[i % 2].handle(t) for i, t in enumerate(workload)]
    datapack = fresh_datapack(mem, "bench")
    mem_agents = [SupportAgent(f"mem-{i}", mem, datapack=datapack,
                               reasoning=reasoning) for i in range(2)]
    shared = [mem_agents[i % 2].handle(t) for i, t in enumerate(workload)]
    return {
        "workload": len(workload),
        "baseline": {"tokens": sum(r.tokens for r in base),
                     "steps": sum(r.steps for r in base)},
        "shared": {"tokens": sum(r.tokens for r in shared),
                   "steps": sum(r.steps for r in shared),
                   "reused": sum(1 for r in shared if r.source == "memory")},
        "identical_fix": all(b.fix == s.fix for b, s in zip(base, shared)),
        "fixes": sorted({r.fix for r in shared}),
    }


class CountingReasoning:
    """Wrap reasoning to count real provider calls/tokens spent."""

    def __init__(self, inner):
        self.inner, self.name = inner, inner.name
        self.calls = self.tokens = 0

    def solve(self, ticket):
        sol = self.inner.solve(ticket)
        if "fallback" not in sol.backend and "failed" not in sol.backend:
            self.calls += 1
            self.tokens += sol.tokens_in + sol.tokens_out
        return sol


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--llm", action="store_true",
                    help="also capture the real-LLM benchmark")
    args = ap.parse_args()
    mem = backend()
    results = {
        "measured_on": datetime.date.today().isoformat(),
        "backend": (f"real Meko over MCP ({mem.endpoint})"
                    if isinstance(mem, RemoteMeko) else "offline mock"),
        "demo": run_demo(mem, default_reasoning()),
        "bench_deterministic": run_bench(mem, default_reasoning()),
        "bench_llm": None,
    }
    print("demo:", json.dumps(results["demo"], indent=1))
    print("bench_deterministic:", json.dumps(results["bench_deterministic"]))
    if args.llm:
        reasoning = CountingReasoning(default_reasoning(use_llm=True))
        print("LLM reasoning:", reasoning.name)
        results["demo_llm"] = run_demo(mem, reasoning)
        print("demo_llm:", json.dumps(results["demo_llm"], indent=1))
        bench = run_bench(mem, reasoning)
        bench["model"] = reasoning.name
        bench["llm_failures"] = getattr(reasoning.inner, "last_error", None)
        bench["provider_calls"] = reasoning.calls
        bench["provider_tokens_total"] = reasoning.tokens
        results["bench_llm"] = bench
        print("bench_llm:", json.dumps(bench, indent=1))
    (HERE / "results.json").write_text(json.dumps(results, indent=1))
    print(f"wrote {HERE / 'results.json'}")


if __name__ == "__main__":
    main()
