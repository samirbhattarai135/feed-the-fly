import tempfile
import unittest
from pathlib import Path

from pipeline import codegen
from tests.fixtures import make_tiny


class Regeneration(unittest.TestCase):
    def assert_same(self, sub, committed: Path):
        with tempfile.TemporaryDirectory() as tmp:
            codegen.write(sub, Path(tmp))
            for name in ("fly_connectome.h", "fly_connectome.c"):
                self.assertEqual((Path(tmp) / name).read_bytes(), (committed / name).read_bytes(), name)

    def test_engine_files_reproduce(self):
        self.assert_same(codegen.load_subcircuit(codegen.SUBCIRCUIT_JSON), codegen.ENGINE_SRC)

    def test_tiny_fixture_reproduces(self):
        self.assert_same(make_tiny.build(), make_tiny.OUT_DIR)

    def test_sha_matches_header(self):
        sub = codegen.load_subcircuit(codegen.SUBCIRCUIT_JSON)
        header = (codegen.ENGINE_SRC / "fly_connectome.h").read_text()
        self.assertIn(codegen.canonical_sha256(sub), header)


if __name__ == "__main__":
    unittest.main()
