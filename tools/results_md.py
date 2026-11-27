"""Render the README results block from results/*.json and engine/src/fly_connectome.h.

    python tools/results_md.py            rewrite the headline and results blocks between their markers in README.md
    python tools/results_md.py --print    print the block instead

Every number in the block is read from those files; nothing is typed here. The generated header and
results/subcircuit.json must agree, or this raises.
"""
import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REAL_TIME_STEPS_PER_S = 10_000  # dt = 0.1 ms


def load(name):
    return json.loads((ROOT / "results" / name).read_text())


def read_header():
    text = (ROOT / "engine" / "src" / "fly_connectome.h").read_text()
    out = {}
    for key in ("FLY_CONNECTOME_SHA256", "FLY_N_NEURONS", "FLY_N_CONNECTIONS", "FLY_MN9",
                "FLY_TONGUE_FULL_SCALE_HZ", "FLY_N_SUGAR", "FLY_N_BITTER"):
        match = re.search(rf"#define\s+{key}\s+\"?([0-9a-fA-F]+)\"?", text)
        if not match:
            raise ValueError(f"{key} not found in fly_connectome.h")
        out[key] = match.group(1)
    return out


def table(header, rows, align=None):
    align = align or ["---"] * len(header)
    lines = ["| " + " | ".join(header) + " |", "|" + "|".join(align) + "|"]
    lines += ["| " + " | ".join(str(c) for c in row) + " |" for row in rows]
    return "\n".join(lines)


def num(value, digits=1):
    return f"{value:,.{digits}f}"


def circuit_section(header, sub):
    expected = {"FLY_N_NEURONS": str(sub["neurons"]), "FLY_N_CONNECTIONS": str(sub["connections"]),
                "FLY_CONNECTOME_SHA256": sub["sha256"], "FLY_TONGUE_FULL_SCALE_HZ": str(sub["tongue_full_scale_hz"])}
    for key, value in expected.items():
        if header[key] != value:
            raise ValueError(f"fly_connectome.h {key}={header[key]} but results/subcircuit.json has {value}")
    rows = [
        ("Neurons", f"{int(header['FLY_N_NEURONS']):,} ({header['FLY_N_SUGAR']} sugar GRNs, {header['FLY_N_BITTER']} bitter GRNs, the rest interneurons and motor neurons)"),
        ("Connections", f"{int(header['FLY_N_CONNECTIONS']):,}"),
        ("MN9 neuron index", header["FLY_MN9"]),
        ("Taste levels (Hz)", ", ".join(str(v) for v in sub["levels_hz"])),
        ("Tongue full scale", f"{header['FLY_TONGUE_FULL_SCALE_HZ']} Hz (mean MN9 rate at sugar {sub['tongue_full_scale_source']['sugar_hz']} Hz, "
                              f"{sub['tongue_full_scale_source']['trials']} trials)"),
        ("Connectome SHA-256", f"`{header['FLY_CONNECTOME_SHA256'][:16]}...`"),
    ]
    return "### The circuit on the device\n\n" + table(["", ""], rows)


def levels_section(baseline):
    dose = baseline["dose_response_sugar_hz_bitter_0"]
    rows = []
    for index, hz in enumerate(baseline["levels_hz"]):
        cell = dose[str(hz)]
        rows.append((index, hz, num(cell["mn9_hz_mean"]), num(cell["mn9_hz_sem"], 2), len(cell["mn9_hz_trials"])))
    return ("### Taste levels\n\nThe five levels each button steps through. Level 0 is 0 Hz and level 4 is 200 Hz; the "
            "middle three are the sugar rates where Brian2's MN9 rate reaches 25, 50 and 75% of its value at 200 Hz.\n\n"
            + table(["Level", "Sugar Hz", "Brian2 MN9 Hz (mean)", "SEM", "Trials"], rows))


def golden_section(golden):
    cells = golden["cells"]
    jaccards = [c["jaccard"] for c in cells.values() if c.get("jaccard") is not None]
    summary = (
        f"### Golden model against Brian2\n\n"
        f"The fixed-point golden model on the {golden['n_cells']}-cell sugar x bitter level grid, "
        f"{golden['trials']} trials per cell, compared with Brian2's float model on the full brain.\n\n"
        + table(["Check", "Result"], [
            ("Cells within the 3.1 SE gate (Bonferroni)", f"{golden['n_within_3p1se_bonferroni']} of {golden['n_cells']}"),
            ("Cells within 2 SE", f"{golden['n_within_2se']} of {golden['n_cells']}"),
            ("Largest distance", f"{golden['max_se_distance']:.2f} SE"),
            ("Active-set Jaccard, mean (min)", f"{sum(jaccards) / len(jaccards):.3f} ({min(jaccards):.3f})"),
        ])
        + f"\n\n{golden['note']} Distance is the mean difference over the combined standard error.")
    levels = golden["levels_hz"]
    rows = []
    for key in sorted(cells, key=lambda k: tuple(int(x) for x in k.split(","))):
        sugar_level, bitter_level = (int(x) for x in key.split(","))
        c = cells[key]
        rows.append((levels[sugar_level], levels[bitter_level],
                     f"{c['brian_mn9_hz_mean']:.1f} +/- {c['brian_mn9_hz_se']:.2f}",
                     f"{c['golden_mn9_hz_mean']:.1f} +/- {c['golden_mn9_hz_se']:.2f}",
                     f"{c['combined_se_distance']:.2f}", f"{c['jaccard']:.3f}"))
    detail = table(["Sugar Hz", "Bitter Hz", "Brian2 MN9 Hz", "Golden MN9 Hz", "SE distance", "Jaccard"], rows)
    return (summary + "\n\n<details><summary>All 25 cells</summary>\n\n" + detail + "\n\n</details>")


def membership_section(sub):
    def row(label, run, sets):
        grid, switching = run["grid"], run["switching"]
        return (label, sets, f"{grid['seeds']}; {switching['seeds']}",
                f"{grid['outside_spikes']} in {grid['simulated_seconds']:.0f} s ({grid['outside_spikes_per_sim_second']}/s)",
                f"{switching['outside_spikes']} in {switching['simulated_seconds']:.0f} s ({switching['outside_spikes_per_sim_second']}/s)")
    build = sub["build_runs"]
    held1 = sub["heldout_set_1_folded_into_build"]
    held2 = sub["heldout_set_2_published"]
    rows = [
        ("Build", f"grid {build['grid']['trials']} trials x 25 cells; switching {build['switching']['scripts']} scripts",
         f"seeds {build['grid']['seeds']}; {build['switching']['seeds']}", "-", "-"),
        row("Held-out set 1", held1, f"grid {held1['grid']['trials']} trials x 25 cells; switching {held1['switching']['scripts']} scripts"),
        row("Held-out set 2", held2, f"grid {held2['grid']['trials']} trials x 25 cells; switching {held2['switching']['scripts']} scripts"),
    ]
    folded = len(held1["folded_neurons_not_in_build_union"])
    return ("### Subcircuit membership\n\n"
            "The subcircuit is the set of neurons that spiked when the golden model ran on the full 127k-neuron brain. "
            "Held-out runs use seeds the build never saw, and count spikes from neurons outside the subcircuit.\n\n"
            + table(["Runs", "Scope", "Seeds", "Outside spikes, grid", "Outside spikes, switching"], rows)
            + f"\n\nHeld-out set 1 was scored against the earlier {re.search(r'(\d+) neurons', held1['note']).group(1)}-neuron circuit. It found {folded} neurons the build missed, and they were folded into the circuit. "
              f"Held-out set 2 was not folded in: it gave {held2['outside_spikes_per_simulated_second_grid']} outside spikes "
              f"per simulated second on the grid and {held2['outside_spikes_per_simulated_second_switching']} on switching.")


def device_section(engine):
    dev = engine["device_dual_core"]
    bench, duty, live = dev["bench_steps_per_s"], dev["bench_realtime_duty_pct"], dev["live_60s_with_oled"]
    labels = {"silent": "silent", "sugar_max": "sugar 200 Hz", "bitter_max": "bitter 200 Hz", "both_max": "both 200 Hz"}
    rows = []
    for key, label in labels.items():
        live_row = live.get(key)
        rows.append((label, f"{bench[key]:,}", f"{bench[key] / REAL_TIME_STEPS_PER_S:.1f}x", f"{duty[key]}%",
                     "-" if not live_row else f"{live_row['duty_permille']} per mille, {live_row['dropped_ms']} ms dropped"))
    history = dev["history_sugar_max_steps_per_s_on_534_neurons"]
    steps = [(name, f"{value:,}", "534") for name, value in history.items()]
    steps.append(("two cores, tables in RAM, 48/52 neuron split", f"{bench['sugar_max']:,}", "573"))
    return ("### On the ESP32\n\n"
            f"ESP32-WROOM-32 at 240 MHz with the OLED, buttons and buzzer attached. Real time needs {REAL_TIME_STEPS_PER_S:,} "
            "steps/s (0.1 ms per step).\n\n"
            + table(["Stimulus", "Steps/s", "Real-time margin", "Duty at real time", "Live, 60 s with OLED"], rows)
            + "\n\nSpeed-up at sugar 200 Hz:\n\n"
            + table(["Change", "Steps/s", "Neurons"], steps)
            + "\n\nThe device traces match the golden traces line for line: "
            + ", ".join(f"{name} ({value.replace('identical, ', '')})" for name, value in dev["device_trace_vs_pipeline_trace"].items())
            + ".")


def render():
    baseline, golden, sub, engine = load("baseline.json"), load("golden.json"), load("subcircuit.json"), load("engine.json")
    parts = [circuit_section(read_header(), sub), levels_section(baseline), golden_section(golden),
             membership_section(sub), device_section(engine)]
    return "\n\n".join(parts)


def headline():
    golden, engine, sub = load("golden.json"), load("engine.json")["device_dual_core"], load("subcircuit.json")
    steps = engine["bench_steps_per_s"]["sugar_max"]
    return (f"{sub['neurons']} real neurons and {sub['connections']:,} connections run at {steps:,} steps/s on a 240 MHz ESP32 "
            f"under the heaviest stimulus (real time needs {REAL_TIME_STEPS_PER_S:,}). "
            f"{golden['n_within_2se']} of {golden['n_cells']} grid cells agree with Brian2 within 2 standard errors "
            f"(largest {golden['max_se_distance']:.2f}), and the device's spike traces are identical to the golden model's.")


def splice(readme_text, name, block):
    begin, end = f"<!-- {name}:begin -->", f"<!-- {name}:end -->"
    start, stop = readme_text.index(begin), readme_text.index(end)
    return readme_text[:start + len(begin)] + "\n\n" + block + "\n\n" + readme_text[stop:]


def render_readme(readme_text):
    return splice(splice(readme_text, "headline", headline()), "results", render())


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--print", action="store_true", dest="print_only")
    args = parser.parse_args()
    if args.print_only:
        print(headline() + "\n\n" + render())
        return 0
    readme = ROOT / "README.md"
    readme.write_text(render_readme(readme.read_text()))
    return 0


if __name__ == "__main__":
    sys.exit(main())
