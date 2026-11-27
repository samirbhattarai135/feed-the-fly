"""Build golden `Network`s: the full brain, or the subcircuit induced by a set of FlyWire IDs."""
from dataclasses import dataclass

import numpy as np

from pipeline import connectome
from pipeline.golden import Network

GRN_IDS = connectome.SUGAR_GRN_IDS + connectome.BITTER_GRN_IDS
RASTER_ROWS = 56
PROVISIONAL_LEVELS_HZ = (0, 50, 100, 150, 200)


@dataclass(frozen=True)
class Subcircuit:
    flywire_ids: np.ndarray  # uint64, in SPEC section 5 index order
    net: Network
    raster_rows: tuple[int, ...]
    levels_hz: tuple[int, ...]
    tongue_full_scale_hz: int = 100  # golden mean MN9 rate at top sugar level, bitter 0; see measure_tongue_full_scale

    @property
    def mn9_index(self) -> int:
        return int(np.flatnonzero(self.flywire_ids == connectome.MN9_ID)[0])


def _csr(n: int, pre: np.ndarray, post: np.ndarray, count: np.ndarray):
    order = np.lexsort((post, pre))
    row_ptr = np.zeros(n + 1, np.int64)
    np.cumsum(np.bincount(pre, minlength=n), out=row_ptr[1:])
    return row_ptr, post[order], count[order]


def full_brain() -> Network:
    con = connectome.load_connectivity()
    n = len(connectome.load_neuron_ids())
    row_ptr, col, count = _csr(n, con["Presynaptic_Index"].to_numpy(), con["Postsynaptic_Index"].to_numpy(),
                               con["Excitatory x Connectivity"].to_numpy())
    index_of = {fid: i for i, fid in enumerate(connectome.load_neuron_ids())}
    return Network(row_ptr, col, count, np.array([index_of[f] for f in GRN_IDS]))


def spec_order(ids) -> np.ndarray:
    """GRNs (sugar then bitter) first, then every other ID ascending."""
    rest = sorted(set(int(i) for i in ids) - set(GRN_IDS))
    return np.array(list(GRN_IDS) + rest, dtype=np.uint64)


def subnetwork(ids) -> tuple[np.ndarray, Network]:
    ordered = spec_order(ids)
    con = connectome.load_connectivity()
    position = {int(f): k for k, f in enumerate(ordered)}
    keep = con["Presynaptic_ID"].isin(position) & con["Postsynaptic_ID"].isin(position)
    sub = con[keep]
    pre = sub["Presynaptic_ID"].map(position).to_numpy()
    post = sub["Postsynaptic_ID"].map(position).to_numpy()
    row_ptr, col, count = _csr(len(ordered), pre, post, sub["Excitatory x Connectivity"].to_numpy())
    return ordered, Network(row_ptr, col, count.astype(np.int64), np.arange(42))


def rank_raster_rows(ids: np.ndarray, rate_by_condition: np.ndarray) -> tuple[int, ...]:
    """SPEC rule: sugar GRNs, bitter GRNs, interneurons ranked by rate change across conditions, MN9 last.

    rate_by_condition has shape (conditions, n) in Hz. Rate change = max - min over conditions.
    """
    mn9 = int(np.flatnonzero(ids == connectome.MN9_ID)[0])
    spread = rate_by_condition.max(axis=0) - rate_by_condition.min(axis=0)
    others = [i for i in range(42, len(ids)) if i != mn9]
    others.sort(key=lambda i: (-spread[i], i))
    return tuple(list(range(42)) + others[: RASTER_ROWS - 43] + [mn9])


def grid_rates(net: Network, levels_hz, trials: int, steps: int = 10000) -> np.ndarray:
    """Mean per-neuron rate (Hz) for each (sugar, bitter) level pair; shape (levels^2, n)."""
    from pipeline.golden import Golden
    out = []
    for sugar in levels_hz:
        for bitter in levels_hz:
            counts = np.zeros(net.n)
            for trial in range(trials):
                sim = Golden(net, 1000 + trial)
                sim.set_input_hz(sugar, bitter)
                for _ in range(steps):
                    counts[sim.step()] += 1
            out.append(counts / trials / (steps * 1e-4))
    return np.array(out)


def measure_tongue_full_scale(sub: Subcircuit, trials: int = 30, steps: int = 10000, seed_base: int = 30000) -> dict:
    """Mean MN9 rate (Hz) of the golden model at the top sugar level with bitter 0, over seeded trials."""
    from pipeline.golden import Golden
    rates = []
    for t in range(trials):
        sim = Golden(sub.net, seed_base + t)
        sim.set_input_hz(sub.levels_hz[-1], 0)
        spikes = sum(int(sub.mn9_index in sim.step()) for _ in range(steps))
        rates.append(spikes / (steps * 1e-4))
    return {"mean_hz": float(np.mean(rates)), "trials": trials, "seed_base": seed_base,
            "sugar_hz": sub.levels_hz[-1], "bitter_hz": 0, "rounded_hz": int(round(float(np.mean(rates))))}


def main() -> None:
    """Build the pinned subcircuit from membership build runs.

    python -m pipeline.extract --levels 0 50 100 150 200 --runs results/runs/build_grid.json ...
    """
    import argparse
    import json

    from pipeline import codegen

    parser = argparse.ArgumentParser()
    parser.add_argument("--runs", nargs="+", required=True)
    parser.add_argument("--folded-runs", nargs="*", default=[], help="held-out runs absorbed into the build set")
    parser.add_argument("--levels", type=int, nargs="+", required=True)
    parser.add_argument("--rank-trials", type=int, default=3, help="golden trials per cell for raster ranking")
    args = parser.parse_args()
    fired = set(GRN_IDS)
    for path in args.runs:
        with open(path) as stream:
            fired |= set(json.load(stream)["fired_flywire_ids"])
    folded = set()
    for path in args.folded_runs:
        with open(path) as stream:
            folded |= set(json.load(stream)["fired_flywire_ids"])
    absorbed = sorted(folded - fired)
    fired |= folded
    ids, net = subnetwork(fired)
    rows = rank_raster_rows(ids, grid_rates(net, args.levels, args.rank_trials))
    sub = Subcircuit(ids, net, rows, tuple(args.levels))
    tongue = measure_tongue_full_scale(sub)
    sub = Subcircuit(ids, net, rows, tuple(args.levels), tongue["rounded_hz"])
    codegen.save_subcircuit(sub, codegen.SUBCIRCUIT_JSON, {"tongue_full_scale_source": tongue, "build_runs": args.runs,
                                                   "folded_heldout_runs": args.folded_runs,
                                                   "folded_neurons_not_in_build_union": absorbed})
    print(f"subcircuit: {net.n} neurons, {len(net.col)} connections")


if __name__ == "__main__":
    main()
