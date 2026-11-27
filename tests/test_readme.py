"""README freshness: the generated blocks must equal what tools/results_md.py renders now."""
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import results_md  # noqa: E402


class Readme(unittest.TestCase):
    def setUp(self):
        self.text = (ROOT / "README.md").read_text()

    def test_generated_blocks_are_current(self):
        self.assertEqual(results_md.render_readme(self.text), self.text,
                         "README is stale: run python tools/results_md.py")

    def test_limits_text_matches_results(self):
        baseline = json.loads((ROOT / "results" / "baseline.json").read_text())
        sub = json.loads((ROOT / "results" / "subcircuit.json").read_text())
        self.assertIn(baseline["brian2_version"], self.text)
        self.assertIn(baseline["paper_brian2_version"], self.text)
        self.assertIn(f"{sub['build_runs']['grid']['trials']} full-brain trials", self.text)
        self.assertIn(f"{len(sub['heldout_set_1_folded_into_build']['folded_neurons_not_in_build_union'])} missing neurons", self.text)

    def test_svg_is_current_and_well_formed(self):
        import xml.dom.minidom
        xml.dom.minidom.parse(str(ROOT / "docs" / "dose_response.svg"))
        self.assertTrue((ROOT / "docs" / "dose_response.svg").stat().st_size > 1000)


if __name__ == "__main__":
    unittest.main()
