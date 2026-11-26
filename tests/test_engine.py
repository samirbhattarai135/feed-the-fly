"""Diff the C engine's trace against pipeline/trace.py for every script in tests/scripts/.

Each connectome (the generated one in engine/src, and tests/fixtures/tiny if present) is built into
its own temp dir with copies of the engine sources, so quoted includes cannot pick up the wrong
fly_connectome.h.
"""
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "engine" / "src"
HOST = ROOT / "tests" / "engine_host"
SCRIPTS = sorted((ROOT / "tests" / "scripts").glob("*.json"))
CFLAGS = ["clang", "-std=c11", "-Wall", "-Wextra", "-Werror", "-O2"]


def build(connectome_dir: Path, out_dir: Path, sanitize: bool = False) -> Path:
    for name in ("fly_engine.c", "fly_engine.h", "fly_math.h"):
        shutil.copy(SRC / name, out_dir / name)
    for name in ("fly_connectome.c", "fly_connectome.h"):
        shutil.copy(connectome_dir / name, out_dir / name)
    exe = out_dir / "trace_runner"
    flags = CFLAGS + (["-fsanitize=address,undefined"] if sanitize else [])
    subprocess.run(flags + [f"-I{out_dir}", str(HOST / "trace_runner.c"), str(out_dir / "fly_engine.c"),
                            str(out_dir / "fly_connectome.c"), "-o", str(exe)], check=True)
    return exe


def event_args(script: dict) -> list[str]:
    events = sorted(script["events"], key=lambda e: e["t"])  # stable: later duplicates win
    return [f"{e['t']}:{e['sugar_hz']}:{e['bitter_hz']}" for e in events]


def c_trace(exe: Path, script: dict) -> list[str]:
    cmd = [str(exe), str(script["seed"]), str(script["steps"]), *event_args(script)]
    return subprocess.run(cmd, check=True, capture_output=True, text=True).stdout.splitlines()


def golden_trace(script_path: Path, fixture: Path | None) -> list[str]:
    cmd = [sys.executable, "-m", "pipeline.trace", str(script_path)]
    if fixture:
        cmd += ["--fixture", str(fixture)]
    return subprocess.run(cmd, check=True, capture_output=True, text=True, cwd=ROOT).stdout.splitlines()


def first_difference(got: list[str], want: list[str]) -> str | None:
    for n, (g, w) in enumerate(zip(got, want)):
        if g != w:
            return f"line {n}: engine {g[:200]!r} != golden {w[:200]!r}"
    if len(got) != len(want):
        return f"length differs: engine {len(got)} lines, golden {len(want)} lines"
    return None


class _TraceBase:
    connectome_dir: Path = SRC
    fixture: Path | None = None

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.exe = build(cls.connectome_dir, Path(cls._tmp.name))

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def test_scripts(self):
        self.assertTrue(SCRIPTS, "no scripts in tests/scripts")
        for path in SCRIPTS:
            with self.subTest(script=path.name):
                script = json.loads(path.read_text())
                diff = first_difference(c_trace(self.exe, script), golden_trace(path, self.fixture))
                self.assertIsNone(diff, f"{path.name}: {diff}")


@unittest.skipUnless((SRC / "fly_connectome.c").exists(), "generated connectome not present")
class FullConnectomeTrace(_TraceBase, unittest.TestCase):
    pass


FIXTURE = ROOT / "tests" / "fixtures" / "tiny"


@unittest.skipUnless((FIXTURE / "fly_connectome.c").exists(), "tiny fixture not present")
class TinyFixtureTrace(_TraceBase, unittest.TestCase):
    connectome_dir = FIXTURE
    fixture = FIXTURE


class UnitTests(unittest.TestCase):
    def test_helpers_with_sanitizers(self):
        with tempfile.TemporaryDirectory() as tmp:
            exe = Path(tmp) / "unit"
            subprocess.run(CFLAGS + ["-fsanitize=address,undefined", f"-I{SRC}", str(HOST / "unit_tests.c"),
                                     "-o", str(exe)], check=True)
            subprocess.run([str(exe)], check=True)


if __name__ == "__main__":
    unittest.main()
