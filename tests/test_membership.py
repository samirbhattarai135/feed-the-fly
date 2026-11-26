"""Subcircuit run == full-brain run restricted to the subcircuit, spike for spike.

Needs the full 14.7M-connection brain (about 30 s to build, minutes to run), so it only runs with
FLY_HEAVY=1.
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


@unittest.skipUnless(os.environ.get("FLY_HEAVY"), "set FLY_HEAVY=1 to run full-brain tests")
class Membership(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.full = full_brain()
        cls.sub = codegen.load_subcircuit(codegen.SUBCIRCUIT_JSON)
        brain_index = {int(f): i for i, f in enumerate(connectome.load_neuron_ids())}
        cls.to_brain = np.array([brain_index[int(f)] for f in cls.sub.flywire_ids])

    def check(self, name: str, steps: int):
        script = json.loads((SCRIPTS / name).read_text())
        script["steps"] = steps
        member = np.zeros(self.full.n, bool)
        member[self.to_brain] = True
        sub_run = run_script(self.sub.net, script)
        for t, full_spikes, _ in run_script(self.full, script):
            _, sub_spikes, _ = next(sub_run)
            self.assertTrue(member[full_spikes].all(), f"{name} t={t}: spike outside the subcircuit")
            self.assertEqual(list(self.to_brain[sub_spikes]), list(full_spikes), f"{name} t={t}")

    def test_sugar_bitter(self):
        self.check("sugar_bitter.json", 3000)

    def test_switching(self):
        self.check("switching.json", 3000)


if __name__ == "__main__":
    unittest.main()
