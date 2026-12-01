import json

import pytest

from claim_atlas_mcp.graph import path_to_root, traverse
from claim_atlas_mcp.store import FRONTIER, AtlasError, Claim, Store


def test_refs_and_aliases(store):
    claim, node = store.node("rubens-kurlbaum/C1-F01")
    assert (claim.slug, node["id"]) == ("rubens-kurlbaum", "C1-F01")
    assert store.node(f"{claim.root_id}::C1-F01")[1] is node
    assert store.node(claim.root_id)[1]["id"] == "C1-ROOT"
    assert store.edge("rubens-kurlbaum/C1-E01")[1]["id"] == "C1-E01"
    assert store.claim(claim.root_id) is claim


@pytest.mark.parametrize("ref", ["", "nope", "nope/C1-F01", "rubens-kurlbaum/C9-F01", "C1-F01", "rubens-kurlbaum/../x"])
def test_bad_refs(store, ref):
    with pytest.raises(AtlasError):
        store.node(ref)


def test_dataset_loads(store):
    assert store.sha_matches
    assert sum(n["type"] == FRONTIER for c in store.claims.values() for n in c.nodes.values()) == 24
    assert [len(r["refs"]) for r in store.shared()] == [1, 4, 0]


def test_unreadable_dataset(tmp_path):
    with pytest.raises(AtlasError, match="dataset_unreadable"):
        Store(tmp_path)


def test_real_graph_traversal(store):
    for claim in store.claims.values():
        up = traverse(claim, claim.root_node_id, "upstream")
        assert set(up["order"]) == set(claim.nodes)
        assert len({e["id"] for e in up["edges"]}) == len(up["edges"]) == len(claim.edges)
        assert len(up["frontiers"]) == 8
        assert not up["truncated"]
        for node_id in claim.nodes:
            path = path_to_root(claim, node_id)
            assert path is not None
            ends = [node_id] + [edge["target"] for edge in path]
            assert [e["source"] for e in path] == ends[:-1]
            assert ends[-1] == claim.root_node_id
            down = traverse(claim, node_id, "downstream")
            assert claim.root_node_id in down["order"]


def test_depth_limit(store):
    claim = store.claim("rubens-kurlbaum")
    walk = traverse(claim, claim.root_node_id, "upstream", 1)
    assert walk["truncated"]
    assert set(walk["hops"].values()) == {0, 1}


def synthetic(edges):
    ids = ["R", "A", "B", "C"]
    return Claim(
        {
            "slug": "s",
            "rootId": "S",
            "nodes": [{"id": i, "type": "root_claim" if i == "R" else "observation", "depth": 1} for i in ids],
            "edges": [{"id": f"E{n}", "source": s, "target": t} for n, (s, t) in enumerate(edges)],
            "sensitivitySummary": {},
        }
    )


def test_cycle_and_same_depth_edges_terminate():
    claim = synthetic([("A", "R"), ("B", "A"), ("C", "B"), ("A", "C"), ("B", "C")])
    walk = traverse(claim, "R", "upstream")
    assert walk["order"] == ["R", "A", "B", "C"]
    assert walk["hops"] == {"R": 0, "A": 1, "B": 2, "C": 3}
    assert [e["id"] for e in path_to_root(claim, "C")] == ["E2", "E1", "E0"]


def test_unreachable_root():
    assert path_to_root(synthetic([("A", "R")]), "B") is None


def test_hash_mismatch_is_visible(data_dir):
    path = data_dir / "claims.json"
    data = json.loads(path.read_text())
    path.write_text(json.dumps(data))
    assert not Store(data_dir).sha_matches
