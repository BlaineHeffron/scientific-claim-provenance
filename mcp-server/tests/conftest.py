import hashlib
import shutil
from pathlib import Path

import pytest

from claim_atlas_mcp.proposals import Queue
from claim_atlas_mcp.store import Store

REPO = Path(__file__).resolve().parents[2]
WORDS = {"rationale": "Because the source says so.", "resolvingEvidence": "A printed table."}
AUTHOR = {"kind": "agent", "model": "test"}
EDGE = {"source": "C1-N05", "target": "C1-N12", "type": "assumes", "statement": "A test dependency."}
LOCATOR = {"sourceId": "S", "manifestation": "m", "locator": "p. 1", "supportScope": "one sentence"}
NODE = {
    "type": "observation",
    "proposition": "A test proposition.",
    "status": "source_asserted",
    "evidenceClasses": ["OBS"],
    "sensitivity": "unknown",
    "locators": [LOCATOR],
}


@pytest.fixture
def data_dir(tmp_path):
    target = tmp_path / "data"
    shutil.copytree(REPO / "data", target)
    return target


@pytest.fixture
def store(data_dir):
    return Store(data_dir)


@pytest.fixture
def queue(tmp_path, store):
    return Queue(tmp_path / "proposals", store.data_dir)


@pytest.fixture
def env(monkeypatch, tmp_path, data_dir):
    monkeypatch.setenv("ATLAS_DATA_DIR", str(data_dir))
    monkeypatch.setenv("ATLAS_PROPOSALS_DIR", str(tmp_path / "proposals"))
    return tmp_path


def digest(directory):
    return {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(directory.iterdir())}


def body(kind, payload, target=None, **changes):
    return {"kind": kind, "target": {"claim": "rubens-kurlbaum"} | (target or {}), "payload": payload, **WORDS, **changes}


def codes(report):
    return {entry["code"] for entry in report["errors"]}
