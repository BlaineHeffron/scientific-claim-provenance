import ast
import json
import os
import sys

import pytest
from conftest import AUTHOR, EDGE, NODE, body, codes, digest

from claim_atlas_mcp import proposals
from claim_atlas_mcp.proposals import Queue, build
from claim_atlas_mcp.store import PROJECT_DIR, AtlasError, Store

GOOD = body("new_edge", EDGE)


def test_write_then_read(store, queue):
    result = queue.submit(store, GOOD, AUTHOR)
    assert result["written"]
    assert [p.name for p in queue.dir.iterdir()] == [f"{result['id']}.json"]
    saved = queue.get(result["id"])
    assert saved["base"] == store.base
    assert saved["status"] == "pending"
    assert {k: saved[k] for k in GOOD} == GOOD


def test_rejected_writes_nothing(store, queue):
    result = queue.submit(store, body("new_edge", EDGE | {"source": "C1-N99"}), AUTHOR)
    assert result["written"] is False and result["id"] is None
    assert not queue.dir.exists()


def test_duplicate_is_rejected(store, queue):
    first = queue.submit(store, GOOD, AUTHOR)
    second = queue.submit(store, GOOD, AUTHOR)
    assert codes(second["validation"]) == {"duplicate_proposal"}
    assert first["id"] in second["validation"]["errors"][0]["message"]
    assert queue.ids() == [first["id"]]


def test_only_pending_is_written_and_withdrawn_does_not_block(store, queue):
    first = queue.submit(store, GOOD, AUTHOR)
    path = queue.path(first["id"])
    path.write_text(json.dumps(queue.get(first["id"]) | {"status": "withdrawn"}))
    again = queue.submit(store, GOOD | {"status": "accepted"}, AUTHOR)
    assert again["written"] and queue.get(again["id"])["status"] == "pending"


def test_never_overwrites(store, queue, monkeypatch):
    monkeypatch.setattr(proposals.secrets, "token_hex", lambda n: "ab" * n)
    proposal = build(store, GOOD, AUTHOR)
    path = queue._write_new(proposal)
    before = path.read_bytes()
    with pytest.raises(AtlasError, match="id_collision"):
        queue._write_new(proposal | {"rationale": "other"})
    assert path.read_bytes() == before
    assert [p.name for p in queue.dir.iterdir()] == [path.name]


def test_interrupted_write_leaves_nothing(store, queue, monkeypatch):
    def fail(*args):
        raise OSError("disk full")

    monkeypatch.setattr(os, "link", fail)
    with pytest.raises(AtlasError, match="write_failed"):
        queue.submit(store, GOOD, AUTHOR)
    assert list(queue.dir.iterdir()) == []


@pytest.mark.parametrize(
    "bad",
    ["../../etc/passwd", "x", "20261201T131500Z-new-edge-3f9a1c2e/../x", "20261201T131500Z-new-edge-3f9a1c2e\n", "20261201T131500Z-evil-3f9a1c2e"],
)
def test_ids_cannot_escape(queue, bad):
    with pytest.raises(AtlasError, match="bad_id"):
        queue.path(bad)


def test_symlinked_proposal_is_not_read(store, queue, tmp_path):
    secret = tmp_path / "secret.json"
    secret.write_text("{}")
    queue.dir.mkdir()
    name = "20261201T131500Z-new-edge-3f9a1c2e"
    (queue.dir / f"{name}.json").symlink_to(secret)
    with pytest.raises(AtlasError, match="unknown_proposal"):
        queue.get(name)


def test_broken_files_do_not_break_the_queue(store, queue):
    queue.dir.mkdir()
    for number, text in enumerate(["{", "[]"]):
        (queue.dir / f"20261201T13150{number}Z-new-edge-3f9a1c2e.json").write_text(text)
    assert all(isinstance(document, AtlasError) for _, document in queue.documents())
    assert queue.submit(store, GOOD, AUTHOR)["written"]


def test_queue_cannot_live_in_the_data_directory(store):
    for directory in (store.data_dir, store.data_dir / "x"):
        with pytest.raises(AtlasError, match="bad_configuration"):
            Queue(directory, store.data_dir)


def test_modified_dataset_blocks_writes(data_dir, queue):
    path = data_dir / "claims.json"
    path.write_text(json.dumps(json.loads(path.read_text())))
    result = queue.submit(Store(data_dir), GOOD, AUTHOR)
    assert not result["written"] and "sha_mismatch" in codes(result["validation"])


def test_dataset_is_never_touched(store, queue):
    before = digest(store.data_dir)
    queue.submit(store, GOOD, AUTHOR)
    queue.submit(store, body("new_node", {"node": NODE, "edges": []}), AUTHOR)
    assert digest(store.data_dir) == before


def test_package_imports_no_network_module():
    network = {"socket", "ssl", "http", "urllib", "requests", "httpx", "aiohttp", "asyncio", "subprocess", "ftplib", "smtplib"}
    allowed = {"mcp", "jsonschema", "pydantic"} | set(sys.stdlib_module_names)
    for path in (PROJECT_DIR / "src").rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text())):
            names = []
            if isinstance(node, ast.Import):
                names = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom) and not node.level:
                names = [node.module]
            for name in names:
                top = name.split(".")[0]
                assert top in allowed and top not in network, f"{path.name}: {name}"
