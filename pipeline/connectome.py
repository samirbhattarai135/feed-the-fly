"""The FlyWire v630 connectome files shipped with Shiu et al. 2024, and the neurons this project uses.

Run `python -m pipeline.connectome` to download the data into data/ and verify the checksums.
"""
import hashlib
import shutil
import sys
import urllib.request
from dataclasses import dataclass
from pathlib import Path

import pandas as pd

REPO_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = REPO_ROOT / "data"
_SOURCE_URL = "https://github.com/philshiu/Drosophila_brain_model/raw/main/"


@dataclass(frozen=True)
class DataFile:
    name: str
    sha256: str

    @property
    def path(self) -> Path:
        return DATA_DIR / self.name

    @property
    def url(self) -> str:
        return _SOURCE_URL + self.name


CONNECTIVITY = DataFile(
    "2023_03_23_connectivity_630_final.parquet",
    "94db8c650533bc36ffa3223f2e62325d5648b8d6bd31c3a4e1c804628c7557b3",
)
COMPLETENESS = DataFile(
    "2023_03_23_completeness_630_final.csv",
    "e6b71e17671a9bdb05f55e4bc6774640a1418cb7a05125e0fc994ad40f9bfdfb",
)

# Right labellar sugar GRNs, as listed in Shiu's example.ipynb and figures.ipynb.
SUGAR_GRN_IDS: tuple[int, ...] = (
    720575940624963786, 720575940630233916, 720575940637568838, 720575940638202345, 720575940617000768,
    720575940630797113, 720575940632889389, 720575940621754367, 720575940621502051, 720575940640649691,
    720575940639332736, 720575940616885538, 720575940639198653, 720575940620900446, 720575940617937543,
    720575940632425919, 720575940633143833, 720575940612670570, 720575940628853239, 720575940629176663,
    720575940611875570,
)

# Right labellar bitter GRNs, `neu_bitter` in Shiu's figures.ipynb.
BITTER_GRN_IDS: tuple[int, ...] = (
    720575940621778381, 720575940602353632, 720575940617094208, 720575940619197093, 720575940626287336,
    720575940618600651, 720575940627692048, 720575940630195909, 720575940646212996, 720575940610483162,
    720575940645743412, 720575940627578156, 720575940622298631, 720575940621008895, 720575940629146711,
    720575940610259370, 720575940610481370, 720575940619028208, 720575940614281266, 720575940613061118,
    720575940604027168,
)

MN9_ID = 720575940660219265


class ChecksumMismatch(Exception):
    pass


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def verify(data_file: DataFile) -> None:
    actual = _sha256(data_file.path)
    if actual != data_file.sha256:
        raise ChecksumMismatch(f"{data_file.name}: expected {data_file.sha256}, got {actual}")


def fetch(data_file: DataFile) -> Path:
    """Download data_file into data/ unless it is already there, then verify it."""
    if not data_file.path.exists():
        DATA_DIR.mkdir(exist_ok=True)
        partial = data_file.path.with_suffix(data_file.path.suffix + ".part")
        with urllib.request.urlopen(data_file.url) as response, partial.open("wb") as out:
            shutil.copyfileobj(response, out)
        partial.rename(data_file.path)
    verify(data_file)
    return data_file.path


def load_neuron_ids() -> pd.Index:
    """FlyWire IDs in Brian2 index order: position i is neuron i in the connectivity indices."""
    return pd.read_csv(fetch(COMPLETENESS), index_col=0).index


def load_connectivity() -> pd.DataFrame:
    """One row per (pre, post) pair, with Brian2 indices and the signed synapse count."""
    return pd.read_parquet(fetch(CONNECTIVITY))


if __name__ == "__main__":
    for data_file in (CONNECTIVITY, COMPLETENESS):
        print(f"{data_file.name}: ok ({fetch(data_file)})")
    sys.exit(0)
