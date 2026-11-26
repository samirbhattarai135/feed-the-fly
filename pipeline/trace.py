"""Print the SPEC section 7 trace of a stimulus script run on a generated subcircuit.

    python -m pipeline.trace tests/scripts/sugar200.json [--fixture tests/fixtures/tiny]
"""
import argparse
import json
import sys

from pipeline.golden import Network, run_script


def trace_lines(net: Network, script: dict):
    last = script["steps"] - 1
    for t, spiked, sim in run_script(net, script):
        if len(spiked):
            yield f"S {t} " + " ".join(str(int(i)) for i in spiked)
        if t % 1000 == 999 or t == last:
            yield f"H {t} {sim.state_crc32():08x}"


def main() -> None:
    from pipeline import codegen
    parser = argparse.ArgumentParser()
    parser.add_argument("script")
    parser.add_argument("--fixture", default=None, help="directory holding a generated fly_connectome.c")
    args = parser.parse_args()
    net = codegen.load_network(args.fixture)
    with open(args.script) as stream:
        script = json.load(stream)
    for line in trace_lines(net, script):
        sys.stdout.write(line + "\n")


if __name__ == "__main__":
    main()
