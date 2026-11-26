"""Run the golden model on the full brain and collect which neurons ever spike.

    python -m pipeline.membership grid --levels 0 50 100 150 200 --trials 30 --out results/membership_grid.json
    python -m pipeline.membership switching --scripts 40 --out results/membership_switching.json

Workers fork after the 14.7M-connection network is built, so they share it copy-on-write.
"""
import argparse
import json
import multiprocessing as mp
import random
import time

import numpy as np

from pipeline import connectome
from pipeline.extract import full_brain
from pipeline.golden import Golden, run_script

_NET = None


def _init():
    global _NET
    _NET = full_brain()


def _count_grid(job):
    sugar, bitter, seed, steps = job
    sim = Golden(_NET, seed)
    sim.set_input_hz(sugar, bitter)
    counts = np.zeros(_NET.n, np.int32)
    for _ in range(steps):
        counts[sim.step()] += 1
    return job, counts


def _count_script(script):
    counts = np.zeros(_NET.n, np.int32)
    for _, spiked, _ in run_script(_NET, script):
        counts[spiked] += 1
    return script, counts


def switching_scripts(count: int, levels, steps: int = 10000, seed: int = 99):
    rng = random.Random(seed)
    return [{"seed": 5000 + k, "steps": steps,
             "events": [{"t": t, "sugar_hz": rng.choice(levels), "bitter_hz": rng.choice(levels)}
                        for t in range(0, steps, 500)]} for k in range(count)]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=["grid", "switching"])
    parser.add_argument("--levels", type=int, nargs="+", default=[0, 50, 100, 150, 200])
    parser.add_argument("--trials", type=int, default=30)
    parser.add_argument("--scripts", type=int, default=40)
    parser.add_argument("--steps", type=int, default=10000)
    parser.add_argument("--workers", type=int, default=mp.cpu_count())
    parser.add_argument("--out", required=True)
    args = parser.parse_args()
    start = time.time()
    global _NET
    _NET = full_brain()
    built = time.time() - start
    ids = connectome.load_neuron_ids().to_numpy()
    mn9 = int(np.flatnonzero(ids == connectome.MN9_ID)[0])
    with mp.get_context("fork").Pool(args.workers) as pool:
        if args.mode == "grid":
            jobs = [(s, b, 1000 + t, args.steps) for s in args.levels for b in args.levels
                    for t in range(args.trials)]
            results = pool.imap_unordered(_count_grid, jobs)
        else:
            results = pool.imap_unordered(_count_script, switching_scripts(args.scripts, args.levels, args.steps))
        total = np.zeros(_NET.n, np.int64)
        cell_counts = {}
        for n_done, (job, counts) in enumerate(results, 1):
            total += counts
            if args.mode == "grid":
                cell_counts.setdefault((job[0], job[1]), []).append(int(counts[mn9]))
            print(f"{n_done} runs, {time.time() - start:.0f}s, ever-spiked {int((total > 0).sum())}", flush=True)
    fired = ids[total > 0]
    out = {"mode": args.mode, "levels": args.levels, "trials": args.trials, "steps": args.steps,
           "scripts": args.scripts, "workers": args.workers, "network_build_s": round(built, 1),
           "wall_s": round(time.time() - start, 1), "n_fired": int(len(fired)),
           "fired_flywire_ids": sorted(int(i) for i in fired),
           "spike_counts": {str(int(i)): int(c) for i, c in zip(ids[total > 0], total[total > 0])}}
    if args.mode == "grid":
        out["mn9_counts"] = {f"{s},{b}": v for (s, b), v in sorted(cell_counts.items())}
    with open(args.out, "w") as stream:
        json.dump(out, stream)


if __name__ == "__main__":
    main()
