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

![Measured results dashboard](dashboard/dashboard.png)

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

Honesty note: the table above uses a disclosed, deterministic
estimator (~4 chars/token, in `src/memory.py`) and a scripted playbook
so anyone can reproduce it offline at zero API cost. The same
benchmark re-measured with a **real LLM** (Groq `openai/gpt-oss-120b`,
provider-reported usage) is in the next section — the saving holds
with a live model doing the reasoning.

### Same benchmark, real LLM reasoning

Re-measured 2026-12-22 with **Groq `openai/gpt-oss-120b`** doing the
diagnosis (provider-reported token usage; same 40 tickets, same real
local Meko datapack, fresh per run):

| | Tokens | Diagnostic steps |
|---|---:|---:|
| Baseline (no memory) | 15,420 | 196 |
| Shared memory (Meko) | 7,503 | 60 |
| **Saving** | **51.3%** | **69.4%** |

35/40 tickets answered from memory; only 5 root problems ever paid
full LLM price in the shared arm. Fix wording varies between arms
(a live model rephrases; the deterministic arm above is the
identical-fix control), and every stored fix was a sensible,
actionable resolution. Note the LLM baseline prompt carries no
stuffed manual, so this is the conservative comparison — memory
still halves the bill. Capturing this run spent 46 provider calls /
17,838 tokens on a free tier.

## Three agents, living memory, cited traces

The demo is a shift rotation, not a pair trick:

1. **Agent-A** (morning shift) solves the hotel-Wi-Fi VPN ticket from
   scratch and stores the fix **with its diagnostic steps** as a
   decision trace in the datapack.
2. **Agent-B** (night shift, fresh session) gets the paraphrase,
   searches memory first, reuses the fix, and **cites the trace**:
   *"per Agent-A (knowledge v1, match 0.47): Check MTU mismatch…;
   Inspect keepalive interval…"* — the answer carries its receipts.
3. Policy changes: the TCP-443 fallback is deprecated, so the fix is
   **superseded as knowledge v2** (old versions stay in the datapack
   for audit; retrieval prefers the highest version).
4. **Agent-C** (new hire, **read-only** — it cannot solve or write)
   answers the same paraphrase from shared memory alone, with the
   **v2 fix** and its citation. Knowledge transferred to an agent that
   never did the work, and stayed current after the world changed.

That is the difference between a cache and a memory: versioned,
traceable, and shared across sessions, shifts, and agent generations.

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

## Real-LLM reasoning (free)

Reasoning is pluggable (`src/reasoning.py`); accounting is identical
for every backend, and token counts come from the provider's reported
usage when present. Three free routes:

**Groq (what the live numbers below ran on)** — a free Groq API key
plus any OpenAI-compatible client works; if your key lives in a
vault/helper that must not enter the repo, point `LLM_HELPER` at a
command that prints an OpenAI-shaped completion:

```sh
LLM_HELPER=/path/to/groq_chat.py LLM_MODEL=openai/gpt-oss-120b \
    python3 src/demo.py --llm
LLM_HELPER=/path/to/groq_chat.py LLM_MODEL=openai/gpt-oss-120b \
    python3 src/demo.py --bench --llm
```

**Ollama (fully local)**:

```sh
ollama pull qwen2.5:3b && ollama serve
LLM_BASE_URL=http://127.0.0.1:11434/v1 LLM_MODEL=qwen2.5:3b \
    python3 src/demo.py --llm
```

**Any hosted OpenAI-compatible provider** with your own `LLM_API_KEY`
works the same way. If the endpoint is unreachable or returns
unparseable output, the agent falls back to the deterministic
playbook and labels the result — a demo never dies on stage.
`LLM_PACE_SECONDS` spreads calls for free-tier rate limits.

## Dashboard

`dashboard/index.html` is a dependency-free visual summary (demo,
both benchmarks, savings) generated from measured run data:

```sh
python3 dashboard/capture_results.py [--llm]   # writes results.json
python3 dashboard/generate.py                  # writes index.html
```

## Judging criteria → evidence

| Criterion | Evidence in this repo |
|---|---|
| Use of Meko (30%) | Real Meko datapack over MCP (`datapack_create/list`, `context_search`, `memory_add`); search-before-solve, versioned fixes, decision traces; verified live against the open-source server; cloud swaps in by env only |
| Impact (25%) | 84.4% token / 63.2% step saving measured on 40 tickets; repeat ticket −96.5%; new read-only agent productive on day one |
| Technical execution (20%) | 7 tests; wire-shape normalization, trace filtering, version-aware retrieval; pluggable reasoning (playbook / Groq / Ollama) with identical accounting; MCP server included |
| Innovation (15%) | Memory as living, cited, versioned knowledge — superseded fixes, trace-quoting answers, read-only knowledge transfer across agent generations |
| Presentation (10%) | 4:30 video script, visual dashboard from real run data, one-command offline reproduction |

## Repository layout

```
src/agents.py      two support agents, search-before-solve, dummy playbook
src/memory.py      Meko-shaped memory layer: offline mock + real Meko (MCP)
src/reasoning.py   deterministic playbook | real LLM (OpenAI-compatible)
src/demo.py        narrated demo + benchmark (--bench, --llm)
src/mcp_server.py  stdio MCP server exposing the same tool names
tests/             7 tests: reuse, isolation, wire shapes, LLM, living memory
dashboard/         visual results page generated from measured run data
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
