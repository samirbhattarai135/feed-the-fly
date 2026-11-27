"""Export the diagrams of docs/architecture.html as standalone SVG files in docs/img/.

GitHub cannot run the page's JavaScript, so the README embeds these static copies instead.
The page draws each figure in headless Chrome (network blocked, light theme); the colours that the
page sets through CSS variables are then written onto each element, so the files render anywhere.

    python3 tools/export_figures.py [--chrome PATH]
"""
import argparse
import html
import json
import re
import subprocess
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
PAGE = REPO / "docs" / "architecture.html"
OUT_DIR = REPO / "docs" / "img"
DEFAULT_CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"

# output file name -> id of the <svg> in the page
FIGURES = {
    "idea": "idea",
    "pipeline": "pipe",
    "neuron": "neuron",
    "step_phases": "phases",
    "two_cores": "cores",
    "verification": "verify",
    "grid_brian2": "grid",
    "esp32_speed": "bench",
    "speed_history": "hist",
}

EXPORTER = """
<script>
(function () {
  const FIGURES = %s;
  const PROPS = ["fill", "stroke", "stroke-width", "stroke-dasharray", "opacity", "font-family",
                 "font-size", "font-weight", "text-anchor"];
  document.querySelectorAll(".hl").forEach((n) => n.classList.remove("hl"));
  const surface = getComputedStyle(document.documentElement).getPropertyValue("--surface").trim();
  const line = getComputedStyle(document.documentElement).getPropertyValue("--line").trim();
  const out = {};
  for (const [name, id] of Object.entries(FIGURES)) {
    const svg = document.getElementById(id);
    const copy = svg.cloneNode(true);
    const src = [svg, ...svg.querySelectorAll("*")], dst = [copy, ...copy.querySelectorAll("*")];
    src.forEach((node, i) => {
      const cs = getComputedStyle(node), d = dst[i];
      if (i > 0) for (const p of PROPS) { const v = cs.getPropertyValue(p); if (v) d.setAttribute(p, v); }
      for (const a of ["class", "tabindex", "role", "style", "aria-label"]) d.removeAttribute(a);
    });
    const [, , w, h] = copy.getAttribute("viewBox").split(/\\s+/).map(Number);
    copy.setAttribute("xmlns", "http://www.w3.org/2000/svg");
    copy.setAttribute("width", String(w));
    copy.setAttribute("height", String(h));
    const bg = document.createElementNS("http://www.w3.org/2000/svg", "rect");
    for (const [k, v] of Object.entries({ x: 0.5, y: 0.5, width: w - 1, height: h - 1, rx: 8, fill: surface, stroke: line }))
      bg.setAttribute(k, String(v));
    copy.insertBefore(bg, copy.firstChild);
    out[name] = new XMLSerializer().serializeToString(copy);
  }
  const pre = document.createElement("pre");
  pre.id = "figure-export";
  pre.textContent = JSON.stringify(out);
  document.body.appendChild(pre);
})();
</script>
"""


def render_figures(chrome: str) -> dict[str, str]:
    page = PAGE.read_text()
    page = re.sub(r'<meta http-equiv="Content-Security-Policy"[^>]*>', "", page, count=1)
    page = page.replace('<html lang="en">', '<html lang="en" data-theme="light">', 1)
    page = page.replace("</body>", EXPORTER % json.dumps(FIGURES) + "</body>", 1)
    with tempfile.TemporaryDirectory() as tmp:
        copy = Path(tmp) / "page.html"
        copy.write_text(page)
        dom = subprocess.run(
            [chrome, "--headless=new", f"--user-data-dir={tmp}/profile", "--disable-extensions",
             "--no-first-run", '--host-resolver-rules=MAP * ~NOTFOUND', "--virtual-time-budget=4000",
             "--window-size=1200,3000", "--dump-dom", copy.as_uri()],
            check=True, capture_output=True, text=True, timeout=120,
        ).stdout
    match = re.search(r'<pre id="figure-export">(.*?)</pre>', dom, re.S)
    if not match:
        raise RuntimeError("the page did not produce the figure export; open it in a browser and check the console")
    return json.loads(html.unescape(match.group(1)))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--chrome", default=DEFAULT_CHROME)
    args = parser.parse_args()
    figures = render_figures(args.chrome)
    OUT_DIR.mkdir(exist_ok=True)
    for name, svg in figures.items():
        (OUT_DIR / f"{name}.svg").write_text('<?xml version="1.0" encoding="UTF-8"?>\n' + svg + "\n")
        print(f"docs/img/{name}.svg")


if __name__ == "__main__":
    main()
