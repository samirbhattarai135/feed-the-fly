"""Golden versus Brian2 on the 5x5 level grid (SPEC 7a.3). Every value is reported, pass or fail.

    python -m pipeline.compare --baseline <path>/results/baseline.json --out results/golden.json

Baseline schema (pipeline/baseline.py `stage_write`): `levels_hz` (5), `grid["<sugar_level>,<bitter_level>"]`
with `mn9_hz_mean`, `mn9_hz_sem`, `mn9_hz_trials` (30), `n_active_neurons`, plus `union_flywire_ids`.
Jaccard uses each cell's `active_flywire_ids` when present, else the Brian2 union (flagged in the output).
"""
import argparse
import json
import math
import time
from pathlib import Path

import numpy as np

from pipeline import codegen
from pipeline.golden import Golden

N_TRIALS = 30
GOLDEN_SEED_BASE = 20000  # fixed before any run, never re-rolled
SE_THRESHOLD = 2.0
BONFERRONI_SE = 3.1  # two-sided alpha 0.05 / 25 cells


def sem(values) -> float:
    values = np.asarray(values, float)
    return float(values.std(ddof=1) / math.sqrt(len(values)))


def combined_se_distance(mean1: float, se1: float, mean2: float, se2: float) -> float:
    """|d| / sqrt(se1^2 + se2^2); if both SEs are 0 the means must be equal (0 or infinity)."""
    spread = math.hypot(se1, se2)
    if spread == 0:
        return 0.0 if mean1 == mean2 else math.inf
    return abs(mean1 - mean2) / spread


def jaccard(a, b) -> float:
    a, b = set(a), set(b)
    return len(a & b) / len(a | b) if a | b else 1.0


def compare_cell(brian: dict, golden_rates, golden_active_ids, brian_active_ids) -> dict:
    g_mean, g_se = float(np.mean(golden_rates)), sem(golden_rates)
    z = combined_se_distance(brian["mn9_hz_mean"], brian["mn9_hz_sem"], g_mean, g_se)
    return {"brian_mn9_hz_mean": brian["mn9_hz_mean"], "brian_mn9_hz_se": brian["mn9_hz_sem"],
            "golden_mn9_hz_mean": g_mean, "golden_mn9_hz_se": g_se,
            "diff_hz": g_mean - brian["mn9_hz_mean"], "combined_se_distance": z,
            "within_2se": z <= SE_THRESHOLD, "within_3p1se_bonferroni": z <= BONFERRONI_SE,
            "n_golden_active": len(golden_active_ids), "n_brian_active": brian.get("n_active_neurons"),
            "jaccard": jaccard(golden_active_ids, brian_active_ids)}


def compare(baseline: dict, golden_cells: dict, brian_active_ids: dict | None = None) -> dict:
    """golden_cells[key] = {"rates": [30 MN9 Hz], "active_ids": [FlyWire ids]}; key as in baseline["grid"]."""
    union = baseline["union_flywire_ids"]
    per_cell = brian_active_ids or {k: v["active_flywire_ids"] for k, v in baseline["grid"].items()
                                    if "active_flywire_ids" in v}
    cells = {key: compare_cell(baseline["grid"][key], g["rates"], g["active_ids"], per_cell.get(key, union))
             for key, g in golden_cells.items()}
    z = [c["combined_se_distance"] for c in cells.values()]
    return {"cells": cells, "n_cells": len(cells),
            "gate": "3.1 SE (Bonferroni, chosen by the user); 2 SE is reported alongside",
            "pass": all(c["within_3p1se_bonferroni"] for c in cells.values()),
            "n_within_2se": sum(c["within_2se"] for c in cells.values()),
            "n_within_3p1se_bonferroni": sum(c["within_3p1se_bonferroni"] for c in cells.values()),
            "max_se_distance": max(z) if z else None,
            "jaccard_is_per_cell_brian_set": all(k in per_cell for k in golden_cells),
            "note": "A perfect model is expected to fail about 1 of 25 cells at 2 SE by chance."}


def run_golden_grid(sub, levels_hz, trials: int = N_TRIALS, steps: int = 10000) -> dict:
    out = {}
    for s in range(5):
        for b in range(5):
            rates, active = [], set()
            for t in range(trials):
                sim = Golden(sub.net, GOLDEN_SEED_BASE + 100 * (5 * s + b) + t)
                sim.set_input_hz(levels_hz[s], levels_hz[b])
                count_mn9, seen = 0, set()
                for _ in range(steps):
                    spiked = sim.step()
                    count_mn9 += int(sub.mn9_index in spiked)
                    seen.update(spiked.tolist())
                rates.append(count_mn9 / (steps * 1e-4))
                active |= seen
            out[f"{s},{b}"] = {"rates": rates, "active_ids": sorted(int(sub.flywire_ids[i]) for i in active)}
    return out


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--baseline", required=True)
    parser.add_argument("--out", default="results/golden.json")
    args = parser.parse_args()
    baseline = json.loads(Path(args.baseline).read_text())
    sub = codegen.load_subcircuit(codegen.SUBCIRCUIT_JSON)
    if list(sub.levels_hz) != list(baseline["levels_hz"]):
        raise SystemExit(f"subcircuit levels {sub.levels_hz} != baseline levels {baseline['levels_hz']}")
    start = time.time()
    golden_cells = run_golden_grid(sub, baseline["levels_hz"])
    result = compare(baseline, golden_cells)
    result.update(levels_hz=baseline["levels_hz"], golden_seed_base=GOLDEN_SEED_BASE, trials=N_TRIALS,
                  golden_wall_s=round(time.time() - start, 1), subcircuit_sha256=codegen.canonical_sha256(sub))
    Path(args.out).write_text(json.dumps(result, indent=1))


if __name__ == "__main__":
    main()
