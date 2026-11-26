"""Brian2 float baseline: sugar dose-response, taste levels, and the 5x5 sugar x bitter grid.

    python -m pipeline.baseline dose     # sugar 0..200 Hz, bitter 0     -> results/raw/dose.json
    python -m pipeline.baseline grid     # 5x5 level grid (needs dose)   -> results/raw/grid.json
    python -m pipeline.baseline write    # assemble results/baseline.json

Every trial goes through Shiu's own run_trial(), with both GRN lists as Poisson inputs (42 in all),
even when a rate is 0. Seeds are fixed by the formulas below and never re-rolled.
"""
import json
import math
import platform
import sys
import time
from pathlib import Path

import brian2
import numpy as np
from brian2 import Hz, ms
from joblib import Parallel, delayed

from pipeline import connectome as cn
from pipeline import shiu_model as shiu

RESULTS = cn.REPO_ROOT / "results"
RAW = RESULTS / "raw"
N_TRIALS = 30
T_RUN_MS = 1000
DOSE_RATES = list(range(0, 201, 10))
N_INPUTS = len(cn.SUGAR_GRN_IDS) + len(cn.BITTER_GRN_IDS)
# One seed per (condition, trial); the bases keep dose and grid seeds disjoint.
DOSE_SEED_BASE = 10_000
GRID_SEED_BASE = 20_000


def dose_seed(sugar_hz, trial):
    return DOSE_SEED_BASE + 100 * (sugar_hz // 10) + trial


def grid_seed(sugar_level, bitter_level, trial):
    return GRID_SEED_BASE + 100 * (5 * sugar_level + bitter_level) + trial


def run_one(sugar_hz, bitter_hz, seed, t_run_ms=T_RUN_MS):
    """One trial. Returns {brian neuron index: spike count} for neurons that spiked."""
    idx = {f: i for i, f in enumerate(cn.load_neuron_ids())}
    exc = [idx[i] for i in cn.SUGAR_GRN_IDS]
    exc2 = [idx[i] for i in cn.BITTER_GRN_IDS]
    if len(exc) + len(exc2) != N_INPUTS:
        raise RuntimeError("both GRN lists must be Poisson inputs in every condition")
    params = dict(shiu.default_params, t_run=t_run_ms * ms, r_poi=sugar_hz * Hz, r_poi2=bitter_hz * Hz)
    brian2.seed(seed)
    trains = shiu.run_trial(exc, exc2, [], cn.COMPLETENESS.path, cn.CONNECTIVITY.path, params)
    return {int(k): len(v) for k, v in trains.items()}


def mn9_index():
    return int(cn.load_neuron_ids().get_loc(cn.MN9_ID))


def _run_all(tasks, label):
    """tasks: list of (sugar_hz, bitter_hz, seed). Returns counts per task, in order."""
    start = time.time()
    out = []
    gen = Parallel(n_jobs=-1, return_as="generator")(delayed(run_one)(*t) for t in tasks)
    for n, res in enumerate(gen, 1):
        out.append(res)
        if n % 10 == 0 or n == len(tasks):
            print(f"[{label}] {n}/{len(tasks)} trials, {time.time() - start:.0f} s", flush=True)
    return out


def _summarise(counts_per_trial, mn9):
    rates = [c.get(mn9, 0) / (T_RUN_MS / 1000) for c in counts_per_trial]
    std = float(np.std(rates, ddof=1))
    active = sorted(set().union(*[c.keys() for c in counts_per_trial]))
    return {
        "mn9_hz_mean": float(np.mean(rates)),
        "mn9_hz_std": std,
        "mn9_hz_sem": std / math.sqrt(len(rates)),
        "mn9_hz_trials": rates,
        "n_active_neurons": len(active),
        "active_neurons": active,
    }


def _round10(x):
    return int(math.floor(x / 10 + 0.5) * 10)


def taste_levels(dose):
    """dose: {sugar_hz: summary}. Level rule from SPEC section 5."""
    positive = [hz for hz in sorted(dose) if dose[hz]["mn9_hz_mean"] > 0]
    if not positive:
        raise RuntimeError("no tested sugar rate drives MN9")
    first, top = positive[0], DOSE_RATES[-1]
    return [0, first] + [_round10(first + (top - first) * k / 3) for k in (1, 2)] + [top]


def _save(name, obj):
    RAW.mkdir(parents=True, exist_ok=True)
    (RAW / name).write_text(json.dumps(obj))


def _load(name):
    return json.loads((RAW / name).read_text())


def stage_dose():
    mn9 = mn9_index()
    tasks = [(hz, 0, dose_seed(hz, t)) for hz in DOSE_RATES for t in range(N_TRIALS)]
    start = time.time()
    counts = _run_all(tasks, "dose")
    dose = {}
    for k, hz in enumerate(DOSE_RATES):
        chunk = counts[k * N_TRIALS:(k + 1) * N_TRIALS]
        dose[str(hz)] = dict(_summarise(chunk, mn9), seeds=[t[2] for t in tasks[k * N_TRIALS:(k + 1) * N_TRIALS]],
                             spike_counts=[{str(i): n for i, n in c.items()} for c in chunk])
    _save("dose.json", {"wall_s": time.time() - start, "dose": dose})


def stage_grid():
    mn9 = mn9_index()
    levels = taste_levels({int(k): v for k, v in _load("dose.json")["dose"].items()})
    tasks = [(levels[s], levels[b], grid_seed(s, b, t)) for s in range(5) for b in range(5) for t in range(N_TRIALS)]
    start = time.time()
    counts = _run_all(tasks, "grid")
    grid = {}
    for k in range(25):
        s, b = divmod(k, 5)
        chunk = counts[k * N_TRIALS:(k + 1) * N_TRIALS]
        grid[f"{s},{b}"] = dict(_summarise(chunk, mn9), sugar_level=s, bitter_level=b, sugar_hz=levels[s],
                                bitter_hz=levels[b], seeds=[t[2] for t in tasks[k * N_TRIALS:(k + 1) * N_TRIALS]],
                                spike_counts=[{str(i): n for i, n in c.items()} for c in chunk])
    _save("grid.json", {"wall_s": time.time() - start, "levels": levels, "grid": grid})


def _strip(summary):
    """Drop the bulky per-neuron fields; they stay in results/raw/."""
    return {k: v for k, v in summary.items() if k not in ("spike_counts", "active_neurons")}


def stage_write():
    dose_raw, grid_raw = _load("dose.json"), _load("grid.json")
    levels = grid_raw["levels"]
    union = sorted(set().union(*[set(g["active_neurons"]) for g in grid_raw["grid"].values()]))
    ids = cn.load_neuron_ids()
    p = shiu.default_params
    RESULTS.mkdir(exist_ok=True)
    (RESULTS / "baseline.json").write_text(json.dumps({
        "brian2_version": brian2.__version__,
        "paper_brian2_version": "2.5.1",
        "python_version": platform.python_version(),
        "dt_ms": float(brian2.defaultclock.dt / ms),
        "codegen_target": brian2.prefs.codegen.target,
        "connectome": "FlyWire v630",
        "parameters": {k: str(p[k]) for k in ("v_0", "v_rst", "v_th", "t_mbr", "tau", "t_rfc", "t_dly", "w_syn", "f_poi")}
                      | {"t_run": f"{T_RUN_MS} ms", "n_trials": N_TRIALS, "n_poisson_inputs_per_trial": N_INPUTS},
        "seeds": {"dose": f"{DOSE_SEED_BASE} + 100 * (sugar_hz // 10) + trial", "grid": f"{GRID_SEED_BASE} + 100 * (5 * sugar_level + bitter_level) + trial", "trial": "0..29"},
        "dose_response_sugar_hz_bitter_0": {k: _strip(v) | {"seeds": v["seeds"]} for k, v in dose_raw["dose"].items()},
        "levels_hz": levels,
        "levels_rule": "level 0 = 0; level 1 = smallest tested sugar rate with mean MN9 rate > 0; levels 2..4 evenly spaced from level 1 to 200 Hz, rounded to nearest 10 Hz",
        "grid": {k: _strip(v) for k, v in grid_raw["grid"].items()},
        "union_size": len(union),
        "union_flywire_ids": [int(ids[i]) for i in union],
        "wall_clock_s": {"dose": dose_raw["wall_s"], "grid": grid_raw["wall_s"]},
        "raw_files": ["results/raw/dose.json", "results/raw/grid.json"],
    }, indent=1))


if __name__ == "__main__":
    {"dose": stage_dose, "grid": stage_grid, "write": stage_write}[sys.argv[1]]()
