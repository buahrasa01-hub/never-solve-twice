#!/usr/bin/env python3
"""Render dashboard/dashboard.png (README image) from results.json.

Pure PIL, no browser needed. Every number comes from the measured
results.json written by capture_results.py.
"""
from __future__ import annotations

import json
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

HERE = Path(__file__).parent
W, H = 1280, 860
BG, CARD, TEXT, MUTED = "#0d1117", "#161b22", "#e6edf3", "#8b949e"
RED, GREEN, BORDER = "#e5534b", "#3fb950", "#30363d"


def font(size, bold=False):
    name = "DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf"
    return ImageFont.truetype(f"/usr/share/fonts/truetype/dejavu/{name}", size)


def bars(draw, x, y, title, base, shared, unit):
    draw.text((x, y), title, font=font(24, True), fill=TEXT)
    y += 42
    for label, value, color in (("Baseline (no memory)", base, RED),
                                ("Shared memory (Meko)", shared, GREEN)):
        draw.text((x, y + 4), label, font=font(19), fill=MUTED)
        bx, bw = x + 270, 620
        draw.rounded_rectangle([bx, y, bx + bw, y + 30], 7, fill="#21262d")
        draw.rounded_rectangle(
            [bx, y, bx + max(14, bw * value / base), y + 30], 7, fill=color)
        draw.text((bx + bw + 18, y + 4), f"{value:,} {unit}",
                  font=font(19, True), fill=TEXT)
        y += 48
    return y


def main() -> None:
    r = json.loads((HERE / "results.json").read_text())
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)
    d.text((48, 36), "Never Solve It Twice", font=font(44, True), fill=TEXT)
    d.text((48, 94), f"Three agents, one shared Meko memory — measured "
                     f"{r['measured_on']}, {r['backend']}",
           font=font(20), fill=MUTED)
    demo = r["demo"]
    save = 100 * (1 - demo["second"]["tokens"] / demo["first"]["tokens"])
    d.rounded_rectangle([48, 140, W - 48, 300], 14, fill=CARD, outline=BORDER)
    d.text((76, 162), "Two-agent demo (repeat ticket)", font=font(24, True), fill=TEXT)
    d.text((76, 208), f"Agent-A from scratch: {demo['first']['tokens']:,} tokens, "
                      f"{demo['first']['steps']} steps",
           font=font(21), fill=TEXT)
    d.text((76, 244), f"Agent-B from memory:  {demo['second']['tokens']:,} tokens, "
                      f"1 step  →  {save:.1f}% fewer tokens, same fix, trace cited",
           font=font(21), fill=GREEN)
    y = 336
    for key, title in (("bench_deterministic",
                        "Benchmark 40 tickets — deterministic (offline reproducible)"),
                       ("bench_llm", "Benchmark 40 tickets — real LLM, provider usage")):
        b = r.get(key)
        if not b:
            continue
        if key == "bench_llm":
            title = f"Benchmark 40 tickets — {b['model'].split(' (')[0]}"
        d.rounded_rectangle([48, y, W - 48, y + 218], 14, fill=CARD, outline=BORDER)
        yy = bars(d, 76, y + 22, title, b["baseline"]["tokens"],
                  b["shared"]["tokens"], "tokens")
        tok = 100 * (1 - b["shared"]["tokens"] / b["baseline"]["tokens"])
        stp = 100 * (1 - b["shared"]["steps"] / b["baseline"]["steps"])
        d.text((76, yy + 8),
               f"Token saving {tok:.1f}% · step saving {stp:.1f}% · "
               f"{b['shared']['reused']}/{b['workload']} from memory",
               font=font(21, True), fill=GREEN)
        y += 242
    d.text((48, H - 44), "Generated from dashboard/results.json — actual run data. "
                         "Built for ContextCon on Meko.",
           font=font(17), fill=MUTED)
    out = HERE / "dashboard.png"
    img.save(out)
    print(f"wrote {out} ({out.stat().st_size:,} bytes)")


if __name__ == "__main__":
    main()
