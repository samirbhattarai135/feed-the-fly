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


def _trial_path(stage, sugar_hz, bitter_hz, trial):
    return RAW / stage / f"s{sugar_hz}_b{bitter_hz}_t{trial}.json"


def run_and_save(stage, sugar_hz, bitter_hz, trial, seed):
    """Run one trial unless its file exists; the file is written only when the trial is complete."""
    path = _trial_path(stage, sugar_hz, bitter_hz, trial)
    if path.exists():
        return
    started = time.time()
    counts = run_one(sugar_hz, bitter_hz, seed)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps({"sugar_hz": sugar_hz, "bitter_hz": bitter_hz, "trial": trial, "seed": seed,
                               "wall_s": time.time() - started, "counts": {str(k): v for k, v in counts.items()}}))
    tmp.rename(path)


def _run_all(stage, tasks, n_jobs):
    """tasks: list of (sugar_hz, bitter_hz, trial, seed). Skips finished trials; logs progress."""
    todo = [t for t in tasks if not _trial_path(stage, *t[:3]).exists()]
    print(f"[{stage}] {len(tasks) - len(todo)} done, {len(todo)} to run, n_jobs={n_jobs}", flush=True)
    start = time.time()
    gen = Parallel(n_jobs=n_jobs, return_as="generator_unordered")(delayed(run_and_save)(stage, *t) for t in todo)
    for n, _ in enumerate(gen, 1):
        print(f"[{stage}] {n}/{len(todo)} trials, {time.time() - start:.0f} s", flush=True)
    return time.time() - start


def _collect(stage, tasks):
    """Per-trial counts {int: int} in task order, plus the summed worker wall time."""
    docs = [json.loads(_trial_path(stage, *t[:3]).read_text()) for t in tasks]
    return [{int(k): v for k, v in d["counts"].items()} for d in docs], sum(d["wall_s"] for d in docs)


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


def _conditions(stage, conds, mn9):
    """conds: list of (key, sugar_hz, bitter_hz, seed_fn). Summaries from the per-trial files."""
    out = {}
    for key, sugar_hz, bitter_hz, seed_fn in conds:
        tasks = [(sugar_hz, bitter_hz, t, seed_fn(t)) for t in range(N_TRIALS)]
        counts, _ = _collect(stage, tasks)
        out[key] = dict(_summarise(counts, mn9), sugar_hz=sugar_hz, bitter_hz=bitter_hz,
                        seeds=[t[3] for t in tasks])
    return out


def _dose_conds():
    return [(str(hz), hz, 0, lambda t, hz=hz: dose_seed(hz, t)) for hz in DOSE_RATES]


def _grid_conds(levels):
    return [(f"{s},{b}", levels[s], levels[b], lambda t, s=s, b=b: grid_seed(s, b, t))
            for s in range(5) for b in range(5)]


def _tasks(conds):
    return [(hz_s, hz_b, t, seed(t)) for _, hz_s, hz_b, seed in conds for t in range(N_TRIALS)]


def stage_dose(n_jobs):
    wall = _run_all("dose", _tasks(_dose_conds()), n_jobs)
    dose = _conditions("dose", _dose_conds(), mn9_index())
    levels = taste_levels({int(k): v for k, v in dose.items()})
    _save("dose.json", {"wall_s_this_invocation": wall, "dose": dose, "levels": levels})
    print("DOSE MN9 means:", {k: round(v["mn9_hz_mean"], 2) for k, v in dose.items()})
    print("LEVELS:", levels, flush=True)


def stage_grid(n_jobs):
    levels = _load("dose.json")["levels"]
    wall = _run_all("grid", _tasks(_grid_conds(levels)), n_jobs)
    grid = _conditions("grid", _grid_conds(levels), mn9_index())
    _save("grid.json", {"wall_s_this_invocation": wall, "levels": levels, "grid": grid})
    print("GRID MN9 means:", {k: round(v["mn9_hz_mean"], 2) for k, v in grid.items()}, flush=True)


def _strip(summary):
    """Drop the bulky per-neuron fields; they stay in results/raw/."""
    return {k: v for k, v in summary.items() if k != "active_neurons"}


def stage_write():
    dose_raw, grid_raw = _load("dose.json"), _load("grid.json")
    levels = grid_raw["levels"]
    stage_seconds = {st: _collect(st, _tasks(conds))[1] for st, conds in
                     (("dose", _dose_conds()), ("grid", _grid_conds(levels)))}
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
        "dose_response_sugar_hz_bitter_0": {k: _strip(v) for k, v in dose_raw["dose"].items()},
        "levels_hz": levels,
        "levels_rule": "level 0 = 0; level 1 = smallest tested sugar rate with mean MN9 rate > 0; levels 2..4 evenly spaced from level 1 to 200 Hz, rounded to nearest 10 Hz",
        "grid": {k: _strip(v) | {"active_flywire_ids": sorted(int(ids[i]) for i in v["active_neurons"])}
                 for k, v in grid_raw["grid"].items()},
        "union_size": len(union),
        "union_flywire_ids": [int(ids[i]) for i in union],
        "wall_clock_s": {"summed_worker_seconds": stage_seconds,
                         "note": "elapsed time of the final invocation per stage is in raw/*.json; runs were resumable"},
        "raw_files": "results/raw/{dose,grid}/s<sugar>_b<bitter>_t<trial>.json hold per-trial sparse spike counts (brian index -> count)",
    }, indent=1))


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("stage", choices=["dose", "grid", "write"])
    ap.add_argument("--n-jobs", type=int, default=2)
    args = ap.parse_args()
    {"dose": lambda: stage_dose(args.n_jobs), "grid": lambda: stage_grid(args.n_jobs), "write": stage_write}[args.stage]()
