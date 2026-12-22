#!/usr/bin/env python3
"""Demo + benchmark: Never Solve It Twice (ContextCon theme 02).

Run:  python3 src/demo.py            # narrated demo for the video
      python3 src/demo.py --bench    # measured baseline vs shared memory
      python3 src/demo.py --llm      # real LLM reasoning (LLM_BASE_URL/
                                     # LLM_MODEL env; local Ollama works,
                                     # deterministic fallback if unreachable)
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from agents import PARAPHRASES, PLAYBOOK, SupportAgent, default_reasoning
from memory import LocalMekoMock, RemoteMeko


def backend():
    remote = RemoteMeko.from_env()
    return remote if remote else LocalMekoMock()


def backend_label(mem) -> str:
    if isinstance(mem, RemoteMeko):
        return f"real Meko over MCP ({mem.endpoint})"
    return "local Meko-shaped mock"


def demo(use_llm: bool = False) -> None:
    mem = backend()
    # Fresh datapack per demo run so Agent-A truly starts from zero
    # (the standing contextcon-never-solve-twice datapack already holds
    # memories from earlier runs).
    import time
    name = (f"contextcon-demo-{int(time.time())}"
            if isinstance(mem, RemoteMeko) else "support-shared")
    datapack = mem.resolve_datapack(
        name, "ContextCon hackathon shared memory demo")
    print("=" * 64)
    print("NEVER SOLVE IT TWICE — three agents, one shared memory")
    reasoning = default_reasoning(use_llm)
    print(f"Backend: {backend_label(mem)}")
    print(f"Reasoning: {reasoning.name}")
    print(f"Datapack: {name} ({datapack})")
    print("=" * 64)

    a = SupportAgent("Agent-A (morning shift)", mem, datapack=datapack, reasoning=reasoning)
    b = SupportAgent("Agent-B (night shift, fresh session)", mem, datapack=datapack, reasoning=reasoning)
    c = SupportAgent("Agent-C (new hire, read-only memory)", mem, datapack=datapack, reasoning=reasoning, read_only=True)

    ticket1 = "vpn drops every few minutes on hotel wifi"
    print(f"\n[Customer 1] {ticket1}")
    r1 = a.handle(ticket1)
    print(f"  {r1.agent}: solved from scratch in {r1.steps} steps, "
          f"{r1.tokens} tokens. Fix stored to shared datapack.")
    print(f"  Fix: {r1.fix}")

    ticket2 = PARAPHRASES[ticket1]
    print(f"\n[Customer 2, hours later] {ticket2}")
    r2 = b.handle(ticket2)
    print(f"  {r2.agent}: searched shared memory first "
          f"(match score {r2.memory_score}), reused fix in {r2.steps} step, "
          f"{r2.tokens} tokens.")
    print(f"  Fix: {r2.fix}")
    saved = 100 * (1 - r2.tokens / r1.tokens)
    print(f"  Trace cited: {r2.citation}")
    print(f"\n  -> Same fix, {saved:.1f}% fewer tokens, no re-diagnosis.")

    print("\n[Policy change] TCP 443 fallback deprecated; fix updated to v2.")
    r3 = a.update_fix(
        ticket1,
        "Set MTU 1280, keepalive 10s, force WireGuard-over-HTTPS on hotel Wi-Fi.",
        "TCP 443 fallback deprecated by network policy 2026-12",
        steps=["Deprecation notice received", "Re-verified on hotel Wi-Fi"])
    print(f"  {r3.agent}: stored knowledge v{r3.version} ({r3.citation})")

    print(f"\n[Customer 3, next day] {ticket2}")
    r4 = c.handle(ticket2)
    print(f"  {r4.agent}: read-only, never solved anything, answered from "
          f"shared memory v{r4.version} in {r4.steps} step, {r4.tokens} tokens.")
    print(f"  Fix: {r4.fix}")
    print(f"  Trace cited: {r4.citation}")
    print("\n  -> Knowledge transfer + living memory: the newest agent "
          "answers with the newest fix.")

    if hasattr(mem, "traces"):
        print("\nDecision traces in the datapack:")
        for t in mem.traces(datapack):
            print(f"  [{t['agent']}] {t['event']}: {t['detail']}")


def bench(rounds: int = 4, use_llm: bool = False) -> None:
    tickets = list(PLAYBOOK) + list(PARAPHRASES.values())
    workload = tickets * rounds

    # Baseline: every agent amnesiac, context stuffed every time.
    reasoning = default_reasoning(use_llm)
    base_agents = [SupportAgent(f"base-{i}", None, reasoning=reasoning) for i in range(2)]
    base = [base_agents[i % 2].handle(t) for i, t in enumerate(workload)]

    # Shared memory: same workload, same agents, memory on. Real Meko
    # when a token/key is in env (fresh datapack per run so earlier
    # memories cannot contaminate the measurement), mock otherwise.
    mem = backend()
    if isinstance(mem, RemoteMeko):
        import time
        datapack = mem.resolve_datapack(
            f"contextcon-bench-{int(time.time())}",
            "Never Solve It Twice benchmark (dummy data)")
    else:
        datapack = mem.resolve_datapack("support-shared")
    print(f"Backend: {backend_label(mem)}  datapack: {datapack}")
    print(f"Reasoning: {reasoning.name}")
    mem_agents = [SupportAgent(f"mem-{i}", mem, datapack=datapack, reasoning=reasoning) for i in range(2)]
    shared = [mem_agents[i % 2].handle(t) for i, t in enumerate(workload)]

    def totals(rs):
        return sum(r.tokens for r in rs), sum(r.steps for r in rs)

    bt, bs = totals(base)
    mt, ms = totals(shared)
    reused = sum(1 for r in shared if r.source == "memory")
    same_fix = all(b.fix == s.fix for b, s in zip(base, shared))

    print(f"Workload: {len(workload)} tickets "
          f"({len(PLAYBOOK)} root problems, paraphrased repeats, {rounds} rounds)")
    print(f"{'':<22}{'tokens':>10}{'steps':>8}")
    print(f"{'Baseline (no memory)':<22}{bt:>10,}{bs:>8}")
    print(f"{'Shared memory':<22}{mt:>10,}{ms:>8}")
    print(f"Token saving: {100 * (1 - mt / bt):.1f}%   "
          f"Step saving: {100 * (1 - ms / bs):.1f}%")
    print(f"Tickets answered from memory: {reused}/{len(workload)}")
    print(f"Answer quality: identical fix on every ticket = {same_fix}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--bench", action="store_true")
    ap.add_argument("--llm", action="store_true",
                    help="real LLM reasoning via LLM_BASE_URL/LLM_MODEL")
    args = ap.parse_args()
    bench(use_llm=args.llm) if args.bench else demo(use_llm=args.llm)
