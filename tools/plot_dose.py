"""Write docs/dose_response.svg: Brian2 MN9 rate against sugar rate, from results/baseline.json.

    python tools/plot_dose.py

Standard library only. Error bars are the standard error of the mean of the per-trial values, with the
five taste levels marked. Colors switch with the viewer's light or dark preference.
"""
import json
import math
import statistics
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
W, H = 720, 420
LEFT, RIGHT, TOP, BOTTOM = 64, 24, 52, 56
PLOT_W, PLOT_H = W - LEFT - RIGHT, H - TOP - BOTTOM

STYLE = """
  :root { --bg: #ffffff; --fg: #24292f; --muted: #6e7781; --grid: #d0d7de; --line: #0969da; --level: #bc4c00; }
  @media (prefers-color-scheme: dark) {
    :root { --bg: #0d1117; --fg: #e6edf3; --muted: #8b949e; --grid: #30363d; --line: #58a6ff; --level: #ffa657; }
  }
  text { font-family: -apple-system, "Segoe UI", Helvetica, Arial, sans-serif; fill: var(--fg); font-size: 13px; }
  .muted { fill: var(--muted); font-size: 12px; }
  .grid { stroke: var(--grid); stroke-width: 1; }
  .axis { stroke: var(--muted); stroke-width: 1; }
  .series { fill: none; stroke: var(--line); stroke-width: 2; }
  .dot { fill: var(--line); }
  .err { stroke: var(--line); stroke-width: 1.5; }
  .level { stroke: var(--level); stroke-width: 1.5; stroke-dasharray: 4 4; }
  .levellabel { fill: var(--level); font-size: 12px; font-weight: 600; }
"""


def nice_ceiling(value):
    return math.ceil(value / 20) * 20


def main():
    baseline = json.loads((ROOT / "results" / "baseline.json").read_text())
    dose = baseline["dose_response_sugar_hz_bitter_0"]
    points = []
    for key in sorted(dose, key=int):
        trials = dose[key]["mn9_hz_trials"]
        sem = statistics.stdev(trials) / math.sqrt(len(trials))
        points.append((int(key), statistics.fmean(trials), sem))
    x_max = points[-1][0]
    y_max = nice_ceiling(max(m + s for _, m, s in points) * 1.05)

    def x(hz):
        return LEFT + PLOT_W * hz / x_max

    def y(rate):
        return TOP + PLOT_H * (1 - rate / y_max)

    out = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" role="img" '
           f'aria-labelledby="t d">', "<title id=\"t\">MN9 firing rate against sugar rate</title>",
           f'<desc id="d">Brian2 mean MN9 rate over {len(dose[str(points[0][0])]["mn9_hz_trials"])} trials per point, '
           f'with standard error bars, for sugar from 0 to {x_max} Hz and bitter 0. Five taste levels are marked.</desc>',
           f"<style>{STYLE}</style>", f'<rect width="{W}" height="{H}" rx="6" fill="var(--bg)"/>']
    for tick in range(0, int(y_max) + 1, 20):
        out.append(f'<line class="grid" x1="{LEFT}" x2="{W - RIGHT}" y1="{y(tick):.1f}" y2="{y(tick):.1f}"/>')
        out.append(f'<text class="muted" x="{LEFT - 8}" y="{y(tick) + 4:.1f}" text-anchor="end">{tick}</text>')
    for tick in range(0, x_max + 1, 50):
        out.append(f'<text class="muted" x="{x(tick):.1f}" y="{TOP + PLOT_H + 20}" text-anchor="middle">{tick}</text>')
    out.append(f'<line class="axis" x1="{LEFT}" x2="{W - RIGHT}" y1="{TOP + PLOT_H}" y2="{TOP + PLOT_H}"/>')
    out.append(f'<line class="axis" x1="{LEFT}" x2="{LEFT}" y1="{TOP}" y2="{TOP + PLOT_H}"/>')
    out.append(f'<text x="{LEFT + PLOT_W / 2}" y="{H - 12}" text-anchor="middle">Sugar GRN input rate (Hz)</text>')
    out.append(f'<text x="16" y="{TOP + PLOT_H / 2}" text-anchor="middle" transform="rotate(-90 16 {TOP + PLOT_H / 2})">MN9 rate (Hz)</text>')
    for index, hz in enumerate(baseline["levels_hz"]):
        out.append(f'<line class="level" x1="{x(hz):.1f}" x2="{x(hz):.1f}" y1="{TOP - 8}" y2="{TOP + PLOT_H}"/>')
        out.append(f'<text class="levellabel" x="{x(hz):.1f}" y="{TOP - 14}" text-anchor="middle">L{index}: {hz}</text>')
    path = " ".join(f"{'M' if i == 0 else 'L'}{x(hz):.1f},{y(mean):.1f}" for i, (hz, mean, _) in enumerate(points))
    out.append(f'<path class="series" d="{path}"/>')
    for hz, mean, sem in points:
        out.append(f'<line class="err" x1="{x(hz):.1f}" x2="{x(hz):.1f}" y1="{y(max(mean - sem, 0)):.1f}" y2="{y(mean + sem):.1f}"/>')
        out.append(f'<circle class="dot" cx="{x(hz):.1f}" cy="{y(mean):.1f}" r="3"/>')
    out.append("</svg>")
    target = ROOT / "docs" / "dose_response.svg"
    target.write_text("\n".join(out) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
