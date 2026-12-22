# Never Solve It Twice

**If one agent fixed it yesterday, every agent knows it today.**

Support agents re-diagnose the same root problems forever, because every
session starts from zero: the full manual gets stuffed into the prompt,
the same diagnostic steps run again, the same tokens burn. *Never Solve
It Twice* gives independent support agents **one shared memory** — a
[Meko](https://mekodata.ai) datapack. The first agent to meet a problem
pays full reasoning cost and stores the verified fix plus a decision
trace. Every later agent — different session, different shift, different
wording — **searches memory before solving** and reuses the fix.

Built for **ContextCon** (Yugabyte / Meko), theme 02 — Agentic support.

## The demo in 10 seconds

```
[Customer 1] vpn drops every few minutes on hotel wifi
  Agent-A (morning shift): solved from scratch in 4 steps, 1770 tokens.
  Fix stored to shared datapack.

[Customer 2, hours later] vpn keeps disconnecting on hotel wifi every few minutes
  Agent-B (night shift, fresh session): searched shared memory first
  (match score 0.5401), reused fix in 1 step, 62 tokens.

  -> Same fix, 96.5% fewer tokens, no re-diagnosis.
```

## Measured, not asserted

Workload: 40 tickets, 5 root problems, paraphrased repeats, 4 rounds,
2 agents alternating. Baseline = the same agents with memory disabled
and context stuffed into every prompt. Measured 2026-12-22 against the
**real local Meko server** (open-source build, reproduced identically
on two consecutive runs with a fresh datapack each run) and against the
offline mock, which produced the same numbers.

| | Tokens | Diagnostic steps |
|---|---:|---:|
| Baseline (no memory) | 70,264 | 144 |
| Shared memory (Meko) | 10,946 | 53 |
| **Saving** | **84.4%** | **63.2%** |

- **35/40 tickets answered from memory**; the first occurrence of each
  root problem is the only full-price solve.
- **Quality held equal**: the fix returned was identical to the baseline
  fix on every ticket.
- Single repeat ticket: **1,770 → 62 tokens (−96.5%)**, 4 steps → 1.

Honesty note: token figures use a disclosed, deterministic estimator
(~4 chars/token, in `src/memory.py`), not vendor numbers, and the
default reasoning backend is a scripted playbook so the benchmark
reproduces offline at zero API cost. A real-LLM backend ships in the
repo (below) with identical accounting; re-measuring against a live
model is the next milestone.

## How it works

```
Customer ticket
      |
      v
SupportAgent.handle()
      |-- context_search(datapack, ticket) ---> hit (score >= 0.35)?
      |                                          reuse fix, 1 step,
      |                                          write decision trace
      |-- miss: diagnose (multi-step reasoning), then
      |         memory_add(datapack, problem + verified fix, metadata)
      |         memory_add(datapack, decision trace, kind=trace)
      v
   Answer + trace (who solved it, how, at what match score)
```

- **Search before solve** is the whole trick — and the trust layer is
  the trace: every reuse records which agent solved it originally and
  at what similarity score, so a human can audit why an answer was
  reused instead of re-derived.
- **Paraphrase-robust**: retrieval is semantic (Meko's vector + FTS
  index), so "vpn keeps disconnecting on hotel wifi" finds the fix
  stored for "vpn drops every few minutes on hotel wifi".
- **MCP-native**: the memory layer speaks Meko's MCP tools
  (`datapack_list`, `context_search`, `memory_add`), and the repo also
  ships a stdio MCP server exposing the same tool names, so any MCP
  client (Claude Code, Cursor, Codex…) can join the same shared memory.

## Quick start (offline, 30 seconds)

Python 3.10+, standard library only. No account, no API key.

```sh
git clone https://github.com/buahrasa01-hub/never-solve-twice.git
cd never-solve-twice
python3 src/demo.py            # narrated two-agent demo
python3 src/demo.py --bench    # baseline vs shared-memory benchmark
python3 tests/test_prototype.py
```

Expected output: [`docs/expected-output.txt`](docs/expected-output.txt).

## Run against real Meko

The agents never change; the backend is chosen by environment only.

### Option A — Meko Cloud

1. Create a free account at <https://cloud.mekodata.ai> and an API key
   under **Settings → API Keys**.
2. Run:

```sh
export MEKO_API_KEY=<your key>          # starts with mko_tkn_
python3 src/demo.py                     # creates a fresh datapack, runs live
python3 src/demo.py --bench
```

### Option B — Meko local (open source, what the numbers above ran on)

```sh
git clone https://github.com/yugabyte/meko && cd meko/src/meko
make build context_engine web_ui        # Go 1.26, C compiler, Node >= 22.13
./bin/meko start                        # 127.0.0.1:7777; first start fetches the embedding model
export MEKO_LOCAL_TOKEN=$(./bin/meko token)
cd <this repo>
python3 src/demo.py                     # two agents, real Meko, fresh datapack
python3 src/demo.py --bench             # 40-ticket benchmark, fresh datapack
```

Verified live 2026-12-22 against the local open-source server
(github.com/yugabyte/meko @073f3bb): `datapack_create`/`datapack_list`,
`memory_add` and `context_search` all work end-to-end, metadata
(`fix`, `solved_by`) round-trips, and a paraphrased ticket matched the
stored fix at score 0.839. Two integration lessons are baked into
`src/memory.py`: `datapack_list` returns an empty list unless
`conversation_id`/`agent_id` are sent, and `context_search`'s
server-side `limit` applies before client-side trace filtering, so the
client over-fetches and filters decision traces itself (without this,
reuse drops from 35/40 to 13/40).

## Real-LLM reasoning (free, local)

Reasoning is pluggable (`src/reasoning.py`). Point it at any
OpenAI-compatible endpoint — including a fully local, free model via
[Ollama](https://ollama.com):

```sh
ollama pull qwen2.5:3b && ollama serve
LLM_BASE_URL=http://127.0.0.1:11434/v1 LLM_MODEL=qwen2.5:3b \
    python3 src/demo.py --llm
```

Hosted providers work the same way with your own `LLM_API_KEY`. Token
accounting uses the provider's reported usage when present. If the
endpoint is unreachable or returns unparseable output, the agent falls
back to the deterministic playbook and labels the result — a demo never
dies on stage.

## Repository layout

```
src/agents.py      two support agents, search-before-solve, dummy playbook
src/memory.py      Meko-shaped memory layer: offline mock + real Meko (MCP)
src/reasoning.py   deterministic playbook | real LLM (OpenAI-compatible)
src/demo.py        narrated demo + benchmark (--bench, --llm)
src/mcp_server.py  stdio MCP server exposing the same tool names
tests/             6 tests: reuse, isolation, wire shapes, LLM + fallback
docs/              expected demo/benchmark output
VIDEO-SCRIPT.md    <5-minute demo video script + recording checklist
```

## Why this matters beyond support

Any fleet of agents that meets the same problems repeatedly — coding
agents hitting the same build failure, fraud agents seeing the same
pattern, ops agents re-diagnosing the same outage — pays full reasoning
cost every time its memory resets. One shared, traceable datapack turns
the first solve into infrastructure: new agents are useful on day one,
cost per repeat collapses, and every reuse carries its receipts.

## License

MIT — see [LICENSE](LICENSE).
