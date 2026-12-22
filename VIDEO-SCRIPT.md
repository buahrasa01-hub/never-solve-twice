# Video demo script (<5 minutes) — Never Solve It Twice

Target runtime **4:30**, hard limit 5:00. Screen recording of terminal +
voiceover (English). Judging: use of Meko 30%, impact 25%, technical
execution 20%, innovation 15%, presentation 10% — the script hits them
in that order of emphasis.

## One-line recording commands

```sh
# Terminal 1 — real Meko (preferred take): local open-source server
cd ~/workspace/hackathon/meko-local/src/meko && ./bin/meko start

# Terminal 2 — the demo (fresh datapack is created automatically)
cd ~/workspace/hackathon/contextcon
export MEKO_LOCAL_TOKEN=$(~/workspace/hackathon/meko-local/src/meko/bin/meko token)
python3 src/demo.py          # scene 2–4
python3 src/demo.py --bench  # scene 5
```

Fallback take (no Meko server): same commands without the export —
the offline mock prints identical numbers; the backend line on screen
says which one ran, so narrate accordingly and never claim cloud if it
ran local/mock. Expected output for both commands:
[`docs/expected-output.txt`](docs/expected-output.txt) (mock run; real
Meko differs only in the Backend/Datapack lines and match score).

## Script

| Time | Visual | Narration |
|---|---|---|
| 0:00–0:30 | Title card: "Never Solve It Twice", two agent avatars, empty memory | "Every support agent starts from zero. The same VPN ticket gets re-diagnosed every shift, burning tokens and time. We built agents that never solve the same problem twice." |
| 0:30–1:15 | Run `python3 src/demo.py`; Customer 1 block on screen | "Agent A, morning shift, meets the hotel Wi-Fi VPN ticket first. Four diagnostic steps, 1,770 tokens — and it stores the verified fix, plus a decision trace, into the shared Meko datapack." |
| 1:15–2:00 | Customer 2 paraphrase; Agent B block; highlight score + 62 tokens | "Hours later: a different customer, different words, a fresh session. Agent B searches shared memory before solving, matches the paraphrase, and reuses the fix in one step — 62 tokens. Same answer, 96.5% fewer tokens." |
| 2:00–2:45 | Decision traces printed by the demo; zoom on agent/event/score | "Every reuse is traceable: who solved it, what event, what score. That is the trust layer — memory with receipts, governed in one datapack." |
| 2:45–3:45 | Run `python3 src/demo.py --bench`; table on screen | "Measured, not asserted. Forty tickets, five root problems, paraphrased repeats. Baseline: 70,264 tokens. Shared memory: 10,946 — an 84.4% saving, steps down 63%, 35 of 40 tickets answered from memory, and the fix identical on every ticket. Quality held equal." |
| 3:45–4:15 | Architecture diagram (README) / MCP tool names | "Under the hood: one Meko datapack, MCP tools — context_search before solving, memory_add after. Any MCP client can join the same memory. Reasoning is pluggable: a real LLM, even a free local one, drops in without changing the accounting." |
| 4:15–4:30 | Closing card: repo URL | "Never Solve It Twice. One agent learns, every agent knows. Built for ContextCon on Meko." |

## Numbers that must match the screen

- Demo: 1,770 → 62 tokens, **96.5%** fewer, 4 steps → 1. Match score
  varies by backend (mock 0.5401; real local Meko observed 0.48–0.84) —
  read the score off the recorded take, don't script it.
- Benchmark: 70,264 → 10,946 tokens (**84.4%**), 144 → 53 steps
  (**63.2%**), **35/40** from memory, identical fix = True.

## Recording checklist

- [ ] Terminal font large (≥18pt), dark theme, window maximized, notifications off
- [ ] Backend decided before the take: Meko Cloud (`MEKO_API_KEY`) if the
      datapack issue is resolved, else local Meko (`MEKO_LOCAL_TOKEN`),
      else mock — narration matches the Backend line on screen
- [ ] Dry run once; spoken numbers match `docs/expected-output.txt`
- [ ] Voiceover recorded separately, captions burned in
- [ ] Total runtime under 5:00 (target 4:30); export 1080p MP4
- [ ] Upload (YouTube unlisted or HackerEarth-accepted host), link ready
      for the submission form before 18 Jan 2027 14:59 WIB
