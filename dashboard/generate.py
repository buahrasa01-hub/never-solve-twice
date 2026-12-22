#!/usr/bin/env python3
"""Generate dashboard/index.html from measured run data (results.json).

No external dependencies: charts are inline SVG, styling inline CSS.
Every number on the page comes from dashboard/results.json, which is
written by an actual demo+benchmark run (see README). Regenerate with:

    python3 dashboard/generate.py
"""
from __future__ import annotations

import json
from pathlib import Path

HERE = Path(__file__).parent


def bar(label, value, max_value, color, suffix=""):
    width = max(2.0, 100.0 * value / max_value) if max_value else 2.0
    return f"""
      <div class="bar-row">
        <span class="bar-label">{label}</span>
        <div class="bar-track"><div class="bar" style="width:{width:.1f}%;background:{color}"></div></div>
        <span class="bar-value">{value:,}{suffix}</span>
      </div>"""


def section(title, data, note):
    b, s = data["baseline"], data["shared"]
    tok_save = 100 * (1 - s["tokens"] / b["tokens"])
    step_save = 100 * (1 - s["steps"] / b["steps"])
    return f"""
    <section class="card">
      <h2>{title}</h2>
      <p class="note">{note}</p>
      <h3>Tokens — {data['workload']} tickets</h3>
      {bar("Baseline (no memory)", b["tokens"], b["tokens"], "#e5534b")}
      {bar("Shared memory (Meko)", s["tokens"], b["tokens"], "#3fb950")}
      <h3>Diagnostic steps</h3>
      {bar("Baseline (no memory)", b["steps"], b["steps"], "#e5534b")}
      {bar("Shared memory (Meko)", s["steps"], b["steps"], "#3fb950")}
      <div class="stats">
        <div><strong>{tok_save:.1f}%</strong><span>token saving</span></div>
        <div><strong>{step_save:.1f}%</strong><span>step saving</span></div>
        <div><strong>{s['reused']}/{data['workload']}</strong><span>answered from memory</span></div>
        <div><strong>{'identical' if data['identical_fix'] else 'see notes'}</strong><span>fix quality</span></div>
      </div>
    </section>"""


def main() -> None:
    r = json.loads((HERE / "results.json").read_text())
    d = r["demo"]
    demo_save = 100 * (1 - d["second"]["tokens"] / d["first"]["tokens"])
    sections = section(
        "Benchmark — deterministic reasoning (reproducible offline)",
        r["bench_deterministic"],
        "Scripted playbook, disclosed ~4 chars/token estimator, real local "
        "Meko server. Same numbers on the offline mock.")
    if r.get("bench_llm"):
        sections += section(
            f"Benchmark — real LLM ({r['bench_llm']['model']})",
            r["bench_llm"],
            "Token counts for scratch solves are the provider-reported "
            "usage; memory-reuse accounting unchanged. "
            f"Provider calls spent capturing this run: "
            f"{r['bench_llm'].get('provider_calls', '?')} "
            f"({r['bench_llm'].get('provider_tokens_total', '?'):,} tokens).")
    html = f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Never Solve It Twice — measured results</title>
<style>
  body {{ font-family: system-ui, sans-serif; background:#0d1117; color:#e6edf3;
         margin:0; padding:2rem 1rem; }}
  main {{ max-width: 880px; margin: 0 auto; }}
  h1 {{ font-size: 2rem; margin-bottom:.2rem; }}
  .sub {{ color:#8b949e; margin-top:0; }}
  .card {{ background:#161b22; border:1px solid #30363d; border-radius:12px;
           padding:1.4rem 1.6rem; margin:1.2rem 0; }}
  .note {{ color:#8b949e; font-size:.92rem; }}
  .agents {{ display:grid; grid-template-columns:1fr 1fr; gap:1rem; }}
  .agent {{ background:#0d1117; border:1px solid #30363d; border-radius:10px; padding:1rem; }}
  .agent h3 {{ margin-top:0; }}
  .big {{ font-size:1.9rem; font-weight:700; }}
  .bar-row {{ display:grid; grid-template-columns:190px 1fr 90px; gap:.8rem;
              align-items:center; margin:.45rem 0; }}
  .bar-track {{ background:#21262d; border-radius:6px; height:22px; }}
  .bar {{ height:22px; border-radius:6px; }}
  .bar-value {{ text-align:right; font-variant-numeric:tabular-nums; }}
  .stats {{ display:grid; grid-template-columns:repeat(4,1fr); gap:1rem; margin-top:1.2rem; }}
  .stats div {{ text-align:center; }}
  .stats strong {{ display:block; font-size:1.5rem; color:#3fb950; }}
  .stats span {{ color:#8b949e; font-size:.85rem; }}
  footer {{ color:#8b949e; font-size:.85rem; }}
</style></head><body><main>
  <h1>Never Solve It Twice</h1>
  <p class="sub">Three support agents, one shared Meko memory — measured {r['measured_on']},
     backend: {r['backend']}.</p>

  <section class="card">
    <h2>The two-agent demo</h2>
    <div class="agents">
      <div class="agent">
        <h3>Agent-A (morning shift)</h3>
        <p>“{d['first']['ticket']}”</p>
        <p class="big">{d['first']['tokens']:,} tokens</p>
        <p class="note">Solved from scratch in {d['first']['steps']} steps.
           Fix + decision trace stored to the shared datapack.</p>
        <p>{d['first']['fix']}</p>
      </div>
      <div class="agent">
        <h3>Agent-B (night shift, fresh session)</h3>
        <p>“{d['second']['ticket']}”</p>
        <p class="big">{d['second']['tokens']:,} tokens</p>
        <p class="note">Searched memory first (match score {d['second']['score']}),
           reused the fix in {d['second']['steps']} step — <strong>{demo_save:.1f}%
           fewer tokens</strong>, same fix.</p>
        <p>{d['second']['fix']}</p>
      </div>
    </div>
  </section>
  {sections}
  <footer>Generated from dashboard/results.json by dashboard/generate.py —
  every figure is from an actual run, not an estimate of a run.
  Built for ContextCon on Meko.</footer>
</main></body></html>
"""
    (HERE / "index.html").write_text(html)
    print(f"wrote {HERE / 'index.html'} ({len(html):,} bytes)")


if __name__ == "__main__":
    main()
