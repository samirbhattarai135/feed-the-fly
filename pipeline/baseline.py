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
from concurrent.futures import ProcessPoolExecutor, as_completed
from multiprocessing import get_context
from pathlib import Path

import brian2
import numpy as np
from brian2 import Hz, ms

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


def _setup(sugar_hz, bitter_hz, t_run_ms):
    idx = {f: i for i, f in enumerate(cn.load_neuron_ids())}
    exc = [idx[i] for i in cn.SUGAR_GRN_IDS]
    exc2 = [idx[i] for i in cn.BITTER_GRN_IDS]
    if len(exc) + len(exc2) != N_INPUTS:
        raise RuntimeError("both GRN lists must be Poisson inputs in every condition")
    params = dict(shiu.default_params, t_run=t_run_ms * ms, r_poi=sugar_hz * Hz, r_poi2=bitter_hz * Hz)
    return exc, exc2, params


def rebuild_trains(sugar_hz, bitter_hz, seed, t_run_ms=T_RUN_MS):
    """Reference path: Shiu's run_trial, which rebuilds the whole network. {neuron: spike times in s}."""
    exc, exc2, params = _setup(sugar_hz, bitter_hz, t_run_ms)
    brian2.seed(seed)
    trains = shiu.run_trial(exc, exc2, [], cn.COMPLETENESS.path, cn.CONNECTIVITY.path, params)
    return {int(k): np.asarray(v / brian2.second) for k, v in trains.items()}


def restore_trains(sugar_hz, bitter_hz, seeds, t_run_ms=T_RUN_MS):
    """Fast path: Shiu's create_model and poi once, then store()/restore() and seed() per trial."""
    exc, exc2, params = _setup(sugar_hz, bitter_hz, t_run_ms)
    neu, syn, mon = shiu.create_model(cn.COMPLETENESS.path, cn.CONNECTIVITY.path, params)
    pois, neu = shiu.poi(neu, exc, exc2, params)
    net = brian2.Network(neu, syn, mon, *pois)
    net.store()
    for seed in seeds:
        net.restore()
        brian2.seed(seed)
        net.run(params["t_run"])
        yield {int(k): np.asarray(v / brian2.second) for k, v in shiu.get_spk_trn(mon).items()}


def run_one(sugar_hz, bitter_hz, seed, t_run_ms=T_RUN_MS):
    """One rebuilt trial. Returns {brian neuron index: spike count}."""
    return {k: len(v) for k, v in rebuild_trains(sugar_hz, bitter_hz, seed, t_run_ms).items()}


def _phase(path, cases, t_run_ms):
    """Every trial of the cases on one path, in order. {neuron: spike times} per trial."""
    out = []
    for sugar_hz, bitter_hz, seeds in cases:
        if path == "rebuild":
            out += [rebuild_trains(sugar_hz, bitter_hz, sd, t_run_ms) for sd in seeds]
        else:
            out += list(restore_trains(sugar_hz, bitter_hz, seeds, t_run_ms))
    return out


def check_equivalence(cases=((200, 0, (1, 2, 3)), (100, 100, (4, 5))), t_run_ms=T_RUN_MS):
    """Do rebuild and store/restore give identical spike trains? Returns a JSON-able report.

    Each path runs alone in its own fresh process: Brian2's random stream depends on what ran earlier
    in the same process, so mixing the two paths in one process compares different streams.
    """
    results = {}
    for path in ("rebuild", "restore"):
        with ProcessPoolExecutor(1, mp_context=get_context("spawn")) as pool:
            results[path] = pool.submit(_phase, path, cases, t_run_ms).result()
    keys = [(s, b, sd) for s, b, seeds in cases for sd in seeds]
    report = []
    for (sugar_hz, bitter_hz, seed), slow, fast in zip(keys, results["rebuild"], results["restore"]):
        same = slow.keys() == fast.keys() and all(np.array_equal(slow[k], fast[k]) for k in slow)
        report.append({"sugar_hz": sugar_hz, "bitter_hz": bitter_hz, "seed": seed, "identical": same,
                       "n_spikes_rebuild": int(sum(map(len, slow.values()))),
                       "n_spikes_restore": int(sum(map(len, fast.values())))})
    return report


def _w_reset_report(neu, syn, mon, extra_inputs=()):
    """syn.w before and after a 50 ms run that includes spikes, plus how Brian2 compiled `w` in the reset."""
    before = np.array(syn.w[:] / brian2.volt)
    net = brian2.Network(neu, syn, mon, *extra_inputs)
    net.run(50 * ms)
    after = np.array(syn.w[:] / brian2.volt)
    code = neu.resetter["spike"].codeobj.code
    code_text = code if isinstance(code, str) else str(code)
    return {
        "n_synapses": int(before.size),
        "n_spikes_in_50ms": int(mon.num_spikes),
        "syn_w_identical_before_after": bool(np.array_equal(before, after)),
        "w_is_neurongroup_variable": "w" in neu.variables,
        "reset_abstract_code": neu.resetter["spike"].abstract_code,
        "reset_compiled_w_lines": list(dict.fromkeys(
            ln.strip() for ln in code_text.splitlines() if ln.strip().endswith(" w") or ln.strip() == "w = 0")),
    }


def check_w_reset_tiny():
    """Two neurons, Shiu's equations and reset string, one synapse that carries a spike."""
    p = shiu.default_params
    neu = brian2.NeuronGroup(2, p["eqs"], method="linear", threshold=p["eq_th"], reset=p["eq_rst"],
                             refractory="rfc", namespace=p)
    neu.v = p["v_0"]
    neu.g = 0
    neu.rfc = p["t_rfc"]
    syn = brian2.Synapses(neu, neu, "w : volt", on_pre="g += w", delay=p["t_dly"])
    syn.connect(i=[0], j=[1])
    syn.w = 5 * p["w_syn"]
    neu.v[0] = p["v_th"] + 1 * brian2.mV
    return _w_reset_report(neu, syn, brian2.SpikeMonitor(neu))


def check_w_reset_full():
    """The full v630 model with 200 Hz sugar, built by Shiu's create_model and poi."""
    exc, exc2, params = _setup(200, 0, 50)
    neu, syn, mon = shiu.create_model(cn.COMPLETENESS.path, cn.CONNECTIVITY.path, params)
    pois, neu = shiu.poi(neu, exc, exc2, params)
    return _w_reset_report(neu, syn, mon, pois)


def mn9_index():
    return int(cn.load_neuron_ids().get_loc(cn.MN9_ID))


def _trial_path(stage, sugar_hz, bitter_hz, trial):
    return RAW / stage / f"s{sugar_hz}_b{bitter_hz}_t{trial}.json"


def run_condition(stage, sugar_hz, bitter_hz, items):
    """items: [(trial, seed)]. Builds the network once, skips trials whose file exists."""
    todo = [(t, sd) for t, sd in items if not _trial_path(stage, sugar_hz, bitter_hz, t).exists()]
    if not todo:
        return
    started = time.time()
    for (trial, seed), trains in zip(todo, restore_trains(sugar_hz, bitter_hz, [sd for _, sd in todo])):
        path = _trial_path(stage, sugar_hz, bitter_hz, trial)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps({"sugar_hz": sugar_hz, "bitter_hz": bitter_hz, "trial": trial, "seed": seed,
                                   "path": "store_restore", "wall_s": time.time() - started,
                                   "counts": {str(k): len(v) for k, v in trains.items()}}))
        tmp.rename(path)
        started = time.time()


def _run_all(stage, tasks, n_jobs):
    """tasks: list of (sugar_hz, bitter_hz, trial, seed). One job per condition; logs progress."""
    by_cond = {}
    for sugar_hz, bitter_hz, trial, seed in tasks:
        by_cond.setdefault((sugar_hz, bitter_hz), []).append((trial, seed))
    print(f"[{stage}] {len(by_cond)} conditions, n_jobs={n_jobs}", flush=True)
    start = time.time()
    # A fresh process per condition (max_tasks_per_child=1): Brian2's random stream depends on process
    # history, so this makes every trial reproducible from (condition, seed) alone.
    with ProcessPoolExecutor(n_jobs, mp_context=get_context("spawn"), max_tasks_per_child=1) as pool:
        futures = [pool.submit(run_condition, stage, s, b, items) for (s, b), items in by_cond.items()]
        for n, future in enumerate(as_completed(futures), 1):
            future.result()
            print(f"[{stage}] {n}/{len(by_cond)} conditions, {time.time() - start:.0f} s", flush=True)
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


LEVELS_RULE = ("level 0 = 0, level 4 = 200 Hz; levels 1, 2, 3 = sugar rates where mean MN9 reaches 25%, 50%, 75% of its mean "
               "at 200 Hz (first crossing, linear interpolation between neighbouring tested rates), rounded to the nearest 10 Hz")


def _crossing(rates, means, target):
    for (lo, m_lo), (hi, m_hi) in zip(zip(rates, means), zip(rates[1:], means[1:])):
        if m_lo < target <= m_hi:
            return lo + (hi - lo) * (target - m_lo) / (m_hi - m_lo)
    raise RuntimeError(f"dose-response never reaches {target}")


def taste_levels(dose):
    """dose: {sugar_hz: summary}. Level rule from SPEC section 5."""
    rates = sorted(dose)
    means = [dose[hz]["mn9_hz_mean"] for hz in rates]
    top = means[-1]
    if rates[-1] != DOSE_RATES[-1] or top <= 0:
        raise RuntimeError("200 Hz sugar does not drive MN9")
    return [0] + [_round10(_crossing(rates, means, f * top)) for f in (0.25, 0.5, 0.75)] + [rates[-1]]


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
    dose_raw = _load("dose.json")
    levels = taste_levels({int(k): v for k, v in dose_raw["dose"].items()})
    _save("dose.json", dict(dose_raw, levels=levels))
    print("LEVELS:", levels, flush=True)
    wall = _run_all("grid", _tasks(_grid_conds(levels)), n_jobs)
    grid = _conditions("grid", _grid_conds(levels), mn9_index())
    _save("grid.json", {"wall_s_this_invocation": wall, "levels": levels, "grid": grid})
    print("GRID MN9 means:", {k: round(v["mn9_hz_mean"], 2) for k, v in grid.items()}, flush=True)


def _strip(summary):
    """Drop the bulky per-neuron fields; they stay in results/raw/."""
    return {k: v for k, v in summary.items() if k != "active_neurons"}


def stage_equivalence():
    report = check_equivalence()
    _save("equivalence.json", report)
    print("EQUIVALENCE all identical:", all(r["identical"] for r in report), report, flush=True)


def stage_wcheck():
    report = {"tiny_network": check_w_reset_tiny(), "full_model_200hz_sugar_50ms": check_w_reset_full(),
              "conclusion": "`w = 0` in the reset compiles to a local temporary (cdef int64_t w; w = 0) that is never "
                            "stored; no NeuronGroup or Synapses array is written, so it is a no-op."}
    _save("w_reset_check.json", report)
    print("W_RESET_CHECK", json.dumps(report, indent=1), flush=True)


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
        "levels_rule": LEVELS_RULE,
        "grid": {k: _strip(v) | {"active_flywire_ids": sorted(int(ids[i]) for i in v["active_neurons"])}
                 for k, v in grid_raw["grid"].items()},
        "union_size": len(union),
        "union_flywire_ids": [int(ids[i]) for i in union],
        "wall_clock_s": {"elapsed_dose": dose_raw["wall_s_this_invocation"], "elapsed_grid": grid_raw["wall_s_this_invocation"],
                         "summed_worker_seconds": stage_seconds, "n_workers": 2,
                         "note": "each stage ran in a single uninterrupted invocation on 2 workers on a loaded 8 GB Mac"},
        "rebuild_vs_store_restore": _load("equivalence.json"),
        "w_reset_check": _load("w_reset_check.json"),
        "reproducibility": {
            "rule": "trial = fresh process per condition; build once; for each trial: restore, seed(seed), run",
            "note": "Seeds are not reproducible across different process histories in Brian2 2.11 (evidence: results/raw/equivalence_mixed_process_FIRST_ATTEMPT.json); the fresh-process-per-condition rule removes the dependence.",
            "equivalence_first_attempt_file": "results/raw/equivalence_mixed_process_FIRST_ATTEMPT.json"},
        "raw_files": "results/raw/{dose,grid}/s<sugar>_b<bitter>_t<trial>.json hold per-trial sparse spike counts (brian index -> count)",
    }, indent=1))


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("stage", choices=["dose", "grid", "write", "equivalence", "wcheck"])
    ap.add_argument("--n-jobs", type=int, default=2)
    args = ap.parse_args()
    {"dose": lambda: stage_dose(args.n_jobs), "grid": lambda: stage_grid(args.n_jobs), "write": stage_write,
     "equivalence": stage_equivalence, "wcheck": stage_wcheck}[args.stage]()
