import json
import unittest
from pathlib import Path

import numpy as np

from pipeline import codegen
from pipeline.golden import (CONSTANTS, Golden, Network, run_script, p_from_hz, rshift30, sat32, xorshift32,
                             xorshift_seeds)
from pipeline.trace import trace_lines

SCRIPTS = Path(__file__).parent / "scripts"


class SpecConstants(unittest.TestCase):
    def test_values(self):
        self.assertEqual(CONSTANTS["V_TH"], 458752)
        self.assertEqual(CONSTANTS["W_SYN"], 18022)
        self.assertEqual(CONSTANTS["W_POI"], 4505600)
        self.assertTrue(all(0 < CONSTANTS[k] < 2**31 for k in ("A_M", "A_S", "C_VG")))

    def test_helpers(self):
        self.assertEqual(int(rshift30(np.int64(-(2**29) - 1))), -1)  # arithmetic shift floors
        self.assertEqual(int(rshift30(np.int64(2**29))), 1)
        self.assertEqual(int(sat32(np.int64(2**40))), 2**31 - 1)
        self.assertEqual(int(sat32(np.int64(-(2**40)))), -(2**31))
        self.assertEqual(p_from_hz(0), 0)
        self.assertEqual(p_from_hz(1000), (1000 * 2**32 + 5000) // 10000)

    def test_xorshift(self):
        self.assertEqual(xorshift32(1), 270369)
        self.assertEqual(len(set(xorshift_seeds(7))), 42)


class Behaviour(unittest.TestCase):
    def test_single_spike_delay_and_refractory(self):
        # neuron 0 (input) -> neuron 1 with a huge weight; input rate saturates so it fires on step 0.
        net = Network(np.array([0, 1, 1]), np.array([1]), np.array([2000]), np.array([0]), n_sugar=1)
        sim = Golden(net, 1)
        sim.p = (2**32 - 1, 0)
        sim.step()  # draw -> v[0] > threshold
        spikes = {t: list(sim.step()) for t in range(1, 45)}
        self.assertEqual(spikes[1], [0])
        later = [t for t in spikes if 1 in spikes[t]]
        self.assertTrue(later and later[0] >= 1 + 18)  # delay of 18 steps before neuron 1 even gets g

    def test_delivery_to_refractory_neuron_is_discarded(self):
        net = Network(np.array([0, 1, 1]), np.array([1]), np.array([2000]), np.array([0]), n_sugar=1)
        sim = Golden(net, 1)
        sim.r[1] = 5
        sim.ring[0] = np.array([0])
        sim._deliver(0)
        self.assertEqual(int(sim.g[1]), 0)
        sim.r[1] = 0
        sim._deliver(0)
        self.assertEqual(int(sim.g[1]), 2000 * CONSTANTS["W_SYN"])

    def test_no_saturation_on_scripts(self):
        net = codegen.load_network()
        for name in ("long20k.json", "switching.json"):
            script = json.loads((SCRIPTS / name).read_text())
            script["steps"] = min(script["steps"], 8000)
            sims = [sim for _, _, sim in run_script(net, script)]
            self.assertEqual(sims[-1].sat_events, 0, name)

    def test_silence_stays_at_rest(self):
        net = codegen.load_network()
        sim = Golden(net, 3)
        for _ in range(200):
            self.assertEqual(len(sim.step()), 0)
        self.assertFalse(sim.v.any() or sim.g.any())

    def test_trace_is_deterministic_and_has_final_hash(self):
        script = json.loads((SCRIPTS / "sugar200.json").read_text())
        script["steps"] = 1500
        net = codegen.load_network()
        a, b = list(trace_lines(net, script)), list(trace_lines(net, script))
        self.assertEqual(a, b)
        self.assertEqual([l.split()[1] for l in a if l[0] == "H"], ["999", "1499"])


if __name__ == "__main__":
    unittest.main()
