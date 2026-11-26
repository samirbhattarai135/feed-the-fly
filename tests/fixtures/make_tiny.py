"""Regenerate tests/fixtures/tiny/fly_connectome.{h,c}: 2 sugar + 1 bitter input, 1 interneuron, MN9.

    .venv/bin/python -m tests.fixtures.make_tiny
"""
from pathlib import Path

import numpy as np

from pipeline import codegen, connectome
from pipeline.extract import Subcircuit, _csr
from pipeline.golden import Network

OUT_DIR = Path(__file__).parent / "tiny"
# (pre, post, signed count); neurons 0,1 sugar, 2 bitter, 3 interneuron, 4 MN9
EDGES = [(0, 3, 100), (1, 3, 100), (2, 3, -200), (3, 4, 100), (0, 4, 20), (2, 1, -5), (4, 3, 7)]


def build() -> Subcircuit:
    pre, post, count = (np.array(x, np.int64) for x in zip(*EDGES))
    row_ptr, col, cnt = _csr(5, pre, post, count)
    net = Network(row_ptr, col, cnt, np.arange(3), n_sugar=2)
    ids = np.array([1, 2, 3, 4, connectome.MN9_ID], np.uint64)
    return Subcircuit(ids, net, (0, 1, 2, 3, 4), (0, 50, 100, 150, 200))


if __name__ == "__main__":
    codegen.write(build(), OUT_DIR)
