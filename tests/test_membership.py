"""SPEC 7a.4: full-brain run vs subcircuit run on held-out seeds.

Subcircuit neurons must spike identically in both runs for as long as no outside neuron has
spiked. Outside spikes are reported per simulated second (target zero), not asserted away.
Needs the 14.7M-connection brain (about 30 s to build, minutes to run): FLY_HEAVY=1 only.
"""
import json
import os
import unittest
from pathlib import Path

import numpy as np

from pipeline import codegen, connectome
from pipeline.extract import full_brain
from pipeline.golden import run_script

SCRIPTS = Path(__file__).parent / "scripts"
HELD_OUT_SEEDS = (9501, 9502)  # set 2; build seeds 1000+/5000+ and folded set 1 (9000+) are not reused


@unittest.skipUnless(os.environ.get("FLY_HEAVY"), "set FLY_HEAVY=1 to run full-brain tests")
class Membership(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.full = full_brain()
        cls.sub = codegen.load_subcircuit(codegen.SUBCIRCUIT_JSON)
        brain_index = {int(f): i for i, f in enumerate(connectome.load_neuron_ids())}
        cls.to_brain = np.array([brain_index[int(f)] for f in cls.sub.flywire_ids])
        cls.member = np.zeros(cls.full.n, bool)
        cls.member[cls.to_brain] = True

    def check(self, name: str, seed: int, steps: int = 3000):
        script = json.loads((SCRIPTS / name).read_text())
        script.update(seed=seed, steps=steps)
        sub_run = run_script(self.sub.net, script)
        outside, first_outside = 0, None
        for t, full_spikes, _ in run_script(self.full, script):
            _, sub_spikes, _ = next(sub_run)
            n_out = int((~self.member[full_spikes]).sum())
            outside += n_out
            if n_out and first_outside is None:
                first_outside = t
            if first_outside is None or t < first_outside:
                self.assertEqual(sorted(self.to_brain[sub_spikes]), sorted(full_spikes), f"{name} seed {seed} t={t}")
        print(f"{name} seed {seed}: {outside / (steps * 1e-4):.2f} outside spikes per simulated second, "
              f"first outside spike {first_outside}")

    def test_held_out_seeds(self):
        for seed in HELD_OUT_SEEDS:
            for name in ("sugar_bitter.json", "switching.json"):
                self.check(name, seed)


if __name__ == "__main__":
    unittest.main()
