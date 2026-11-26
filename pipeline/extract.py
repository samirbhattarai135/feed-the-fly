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
