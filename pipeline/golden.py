"""Bit-exact reference of the fixed-point LIF model in docs/SPEC.md sections 2 to 4.

`Network` is a CSR graph plus the indices of the 42 input neurons (sugar first, then bitter).
The same code runs the 534-neuron subcircuit and the 127k-neuron full brain.
"""
import math
import zlib
from dataclasses import dataclass

import numpy as np

DT_MS, T_MBR_MS, TAU_MS = 0.1, 20.0, 5.0
DELAY_STEPS = 18
REFRACTORY_STEPS = 22
N_INPUTS = 42
INT32_MIN, INT32_MAX = -(2**31), 2**31 - 1


def _constants() -> dict[str, int]:
    a_m = math.exp(-DT_MS / T_MBR_MS)
    a_s = math.exp(-DT_MS / TAU_MS)
    c_vg = TAU_MS * (a_m - a_s) / (T_MBR_MS - TAU_MS)
    return {
        "A_M": round(a_m * 2**30),
        "A_S": round(a_s * 2**30),
        "C_VG": round(c_vg * 2**30),
        "V_TH": round(7 * 2**16),
        "W_SYN": round(0.275 * 2**16),
        "W_POI": round(68.75 * 2**16),
    }


CONSTANTS = _constants()
A_M, A_S, C_VG = CONSTANTS["A_M"], CONSTANTS["A_S"], CONSTANTS["C_VG"]
V_TH, W_SYN, W_POI = CONSTANTS["V_TH"], CONSTANTS["W_SYN"], CONSTANTS["W_POI"]


def rshift30(x):
    return (x + (1 << 29)) >> 30


def sat32(x):
    return np.clip(x, INT32_MIN, INT32_MAX)


def p_from_hz(hz: int) -> int:
    if not 0 <= hz <= 1000:
        raise ValueError(f"rate {hz} Hz outside 0..1000")
    return (hz * 2**32 + 5000) // 10000


def xorshift_seeds(base_seed: int, n_inputs: int = N_INPUTS) -> list[int]:
    seeds = []
    for k in range(n_inputs):
        s = (base_seed * 2654435761 + (k + 1) * 0x9E3779B9) % 2**32
        seeds.append(s or 1)
    return seeds


def xorshift32(x: int) -> int:
    x ^= (x << 13) & 0xFFFFFFFF
    x ^= x >> 17
    x ^= (x << 5) & 0xFFFFFFFF
    return x


@dataclass(frozen=True)
class Network:
    row_ptr: np.ndarray  # uint32/int64, len n+1, CSR by presynaptic neuron
    col: np.ndarray      # postsynaptic index
    count: np.ndarray    # signed synapse count
    input_idx: np.ndarray  # input neuron indices: sugar first, then bitter (42 in the real model)
    n_sugar: int = 21

    @property
    def n(self) -> int:
        return len(self.row_ptr) - 1


class Golden:
    def __init__(self, net: Network, seed: int):
        self.net = net
        n = net.n
        self.row_ptr = net.row_ptr.astype(np.int64)
        self.col = net.col.astype(np.int64)
        self.weight = net.count.astype(np.int64) * W_SYN
        self.v = np.zeros(n, np.int64)
        self.g = np.zeros(n, np.int64)
        self.r = np.zeros(n, np.int64)
        self.refractory = np.full(n, REFRACTORY_STEPS, np.int64)
        self.refractory[net.input_idx] = 0
        self.ring = [np.zeros(0, np.int64) for _ in range(DELAY_STEPS)]
        self.rng = xorshift_seeds(seed, len(net.input_idx))
        self.p = (0, 0)  # (sugar, bitter) probabilities * 2^32
        self.t = 0
        self._acc = np.zeros(n, np.int64)
        self.active = np.zeros(0, np.int64)
        self.sat_events = 0  # SPEC section 4: must stay zero in any valid run

    def set_input_hz(self, sugar_hz: int, bitter_hz: int) -> None:
        self.p = (p_from_hz(sugar_hz), p_from_hz(bitter_hz))

    # A neuron with v = g = 0 and r = 0 is a fixed point of the integrator (rshift30(2^29 * 0 + 2^29) = 0),
    # so only the `active` indices (anything nonzero, or refractory) need work. Results are identical to a
    # dense update; this only makes the 127k-neuron full brain tractable.
    def _sat(self, x):
        self.sat_events += int(np.count_nonzero((x < INT32_MIN) | (x > INT32_MAX)))
        return sat32(x)

    def _integrate(self) -> np.ndarray:
        act = self.active
        self.r[act] = np.maximum(self.r[act] - 1, 0)
        live = act[self.r[act] == 0]
        v, g = self.v[live], self.g[live]
        self.v[live] = self._sat(rshift30(v * A_M + g * C_VG))
        self.g[live] = self._sat(rshift30(g * A_S))
        return live

    def _deliver(self, slot: int) -> None:
        pre = self.ring[slot]
        if len(pre) == 0:
            return
        starts, ends = self.row_ptr[pre], self.row_ptr[pre + 1]
        lengths = ends - starts
        offsets = np.cumsum(lengths) - lengths
        idx = np.arange(lengths.sum()) + np.repeat(starts - offsets, lengths)
        cols = self.col[idx]
        open_ = self.r[cols] == 0  # deliveries to refractory neurons are discarded (Brian2: g is "unless refractory")
        cols = cols[open_]
        np.add.at(self._acc, cols, self.weight[idx][open_])
        hit = np.unique(cols)
        self.g[hit] = self._sat(self.g[hit] + self._acc[hit])
        self._acc[hit] = 0

    def _draw_inputs(self) -> None:
        for k in range(len(self.rng)):
            self.rng[k] = xorshift32(self.rng[k])
            p = self.p[0] if k < self.net.n_sugar else self.p[1]
            if self.rng[k] < p:
                i = self.net.input_idx[k]
                self.v[i] = self._sat(self.v[i] + W_POI)

    def step(self) -> np.ndarray:
        live = self._integrate()
        spiked = live[self.v[live] > V_TH]
        slot = self.t % DELAY_STEPS
        self._deliver(slot)
        self._draw_inputs()
        self.ring[slot] = spiked
        self.v[spiked] = 0
        self.g[spiked] = 0
        self.r[spiked] = self.refractory[spiked]
        self.active = np.flatnonzero((self.v != 0) | (self.g != 0) | (self.r > 0))
        self.t += 1
        return spiked

    def state_crc32(self) -> int:
        data = (self.v.astype("<i4").tobytes() + self.g.astype("<i4").tobytes()
                + self.r.astype(np.uint8).tobytes())
        return zlib.crc32(data)


def run_script(net: Network, script: dict):
    """Yield (t, spiked_indices) for every step of a SPEC section 7 stimulus script."""
    events = sorted(script["events"], key=lambda e: e["t"])
    sim = Golden(net, script["seed"])
    e = 0
    for t in range(script["steps"]):
        while e < len(events) and events[e]["t"] <= t:
            sim.set_input_hz(events[e]["sugar_hz"], events[e]["bitter_hz"])
            e += 1
        yield t, sim.step(), sim
