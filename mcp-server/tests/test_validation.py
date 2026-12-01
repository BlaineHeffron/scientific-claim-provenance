import json

import pytest
from conftest import AUTHOR, EDGE, LOCATOR, NODE, REPO, body, codes

from claim_atlas_mcp.proposals import build
from claim_atlas_mcp.store import Store
from claim_atlas_mcp.validation import FORBIDDEN, validate_dataset, validate_proposal


def check(store, document):
    return validate_proposal(store, build(store, document, AUTHOR))


def claim_payload(**changes):
    return {
        "slug": "new-claim",
        "title": "T",
        "citation": "C",
        "recordUrl": "https://doi.org/10.1/x",
        "year": 1999,
        "rootClaim": "A claim.",
        "nodes": [NODE | {"id": "$n1"}],
        "edges": [{"source": "$n1", "target": "$root", "type": "measured_by", "statement": "It rests on it."}],
    } | changes


NEW = {"source": "$new", "target": "C1-ROOT", "type": "measured_by", "statement": "s"}
GOOD = [
    body("new_edge", EDGE),
    body("new_node", {"node": NODE, "edges": [NEW]}),
    body("new_source", LOCATOR, {"nodeId": "C1-F01"}),
    body("challenge", {"aspect": "frontier", "statement": "s", "proposedChange": {"status": "unresolved"}}, {"nodeId": "C1-F01"}),
    body("challenge", {"aspect": "edge", "statement": "s", "proposedChange": {"type": "cites"}}, {"edgeId": "C1-E01"}),
    body("challenge", {"aspect": "wording", "statement": "s", "proposedChange": {"proposition": "p"}}, {"nodeId": "C1-ROOT"}),
    body("new_claim", claim_payload(), {"claim": "new-claim"}),
]


@pytest.mark.parametrize("document", GOOD, ids=lambda d: d["kind"])
def test_good_proposals(store, document):
    report = check(store, document)
    assert report == {"ok": True, "errors": [], "warnings": report["warnings"]}


BAD = {
    "unknown source": (body("new_edge", EDGE | {"source": "C1-N99"}), "unknown_ref"),
    "other claim's node": (body("new_edge", EDGE | {"source": "C2-N01"}), "unknown_ref"),
    "self loop": (body("new_edge", EDGE | {"target": "C1-N05"}), "self_loop"),
    "duplicate": (body("new_edge", {"source": "C1-N01", "target": "C1-ROOT", "type": "measured_by", "statement": "x"}), "duplicate_edge"),
    "edge type": (body("new_edge", EDGE | {"type": "proves"}), "schema"),
    "unknown claim": (body("new_edge", EDGE, {"claim": "nope"}), "unknown_claim"),
    "stray target": (body("new_edge", EDGE, {"nodeId": "C1-N01"}), "schema"),
    "no locator": (body("new_node", {"node": NODE | {"locators": []}, "edges": [NEW]}), "missing_locator"),
    "root node": (body("new_node", {"node": NODE | {"type": "root_claim"}, "edges": [NEW]}), "root_not_allowed"),
    "no edges": (body("new_node", {"node": NODE, "edges": []}), "schema"),
    "unattached edge": (body("new_node", {"node": NODE, "edges": [EDGE]}), "unattached_edge"),
    "final id": (body("new_node", {"node": NODE | {"id": "C1-N99"}, "edges": [NEW]}), "schema"),
    "source needs node": (body("new_source", LOCATOR), "schema"),
    "source unknown node": (body("new_source", LOCATOR, {"nodeId": "C1-F99"}), "unknown_ref"),
    "challenge needs target": (body("challenge", {"aspect": "node", "statement": "s"}), "schema"),
    "aspect": (body("challenge", {"aspect": "frontier", "statement": "s"}, {"nodeId": "C1-N01"}), "aspect_mismatch"),
    "edge aspect on node": (body("challenge", {"aspect": "edge", "statement": "s"}, {"nodeId": "C1-N01"}), "aspect_mismatch"),
    "edge field on node": (body("challenge", {"aspect": "node", "statement": "s", "proposedChange": {"source": "C1-N02"}}, {"nodeId": "C1-N01"}), "wrong_fields"),
    "edge type on node": (body("challenge", {"aspect": "node", "statement": "s", "proposedChange": {"type": "cites"}}, {"nodeId": "C1-N01"}), "schema"),
    "reclassify away locator": (body("challenge", {"aspect": "node", "statement": "s", "proposedChange": {"locators": []}}, {"nodeId": "C1-N01"}), "missing_locator"),
    "claim exists": (body("new_claim", claim_payload(slug="rubens-kurlbaum")), "id_collision"),
    "claim target": (body("new_claim", claim_payload(), {"claim": "other"}), "target_mismatch"),
    "local ids": (body("new_claim", claim_payload(nodes=[NODE | {"id": "$n1"}, NODE | {"id": "$n1"}]), {"claim": "new-claim"}), "id_collision"),
    "unattached": (body("new_claim", claim_payload(edges=[]), {"claim": "new-claim"}), "unattached_node"),
    "http url": (body("new_claim", claim_payload(recordUrl="http://x"), {"claim": "new-claim"}), "schema"),
    "no rationale": (body("new_edge", EDGE, rationale=""), "schema"),
    "long extract": (body("new_edge", EDGE | {"statement": "x" * 801}), "schema"),
}


@pytest.mark.parametrize("name", BAD)
def test_bad_proposals(store, name):
    document, code = BAD[name]
    assert code in codes(check(store, document))


@pytest.mark.parametrize(
    "document",
    [
        body("new_source", LOCATOR | {"locator": "  "}, {"nodeId": "C1-F01"}),
        body("new_source", LOCATOR | {"sourceId": "\t"}, {"nodeId": "C1-F01"}),
        body("new_edge", EDGE | {"statement": " \n"}),
        body("new_node", {"node": NODE | {"proposition": " "}, "edges": [NEW]}),
        body("new_claim", claim_payload(title=" "), {"claim": "new-claim"}),
        body("new_claim", claim_payload(citation=" "), {"claim": "new-claim"}),
        body("new_claim", claim_payload(rootClaim=" "), {"claim": "new-claim"}),
        body("challenge", {"aspect": "node", "statement": " "}, {"nodeId": "C1-N01"}),
        body("new_edge", EDGE, rationale=" "),
        body("new_edge", EDGE, resolvingEvidence=" "),
    ],
)
def test_blank_text_is_rejected(store, document):
    assert "schema" in codes(check(store, document))


@pytest.mark.parametrize(
    "text",
    ["see /home/someone/x", "sources/pdfs/a.pdf", "ccq_ab12", "msg_ab12", "session_id", "sk-" + "a" * 24, "a Cookie here"],
)
def test_forbidden_content(store, text):
    assert "forbidden_content" in codes(check(store, body("new_edge", EDGE, rationale=text)))


def test_forbidden_patterns_match_the_export_validator():
    source = (REPO / "tests/validate_public_export.py").read_text()
    for label, pattern in FORBIDDEN.items():
        assert f'"{label}": r"{pattern}"' in source


def test_cycle_and_parallel_edges_warn(store):
    reverse = {"source": "C1-ROOT", "target": "C1-N01", "type": "assumes", "statement": "s"}
    report = check(store, body("new_edge", reverse))
    assert report["ok"] and {w["code"] for w in report["warnings"]} == {"cycle"}
    parallel = {"source": "C1-N01", "target": "C1-ROOT", "type": "assumes", "statement": "s"}
    assert {w["code"] for w in check(store, body("new_edge", parallel))["warnings"]} == {"parallel_edge"}


def test_stale_base_warns_and_other_dataset_fails(store):
    proposal = build(store, GOOD[0], AUTHOR)
    proposal["base"] = {"datasetId": store.data["datasetId"], "claimsJsonSha256": "0" * 64}
    report = validate_proposal(store, proposal)
    assert report["ok"] and report["warnings"][0]["code"] == "stale_base"
    proposal["base"]["datasetId"] = "OTHER"
    assert "dataset_id_mismatch" in codes(validate_proposal(store, proposal))


def test_published_dataset_is_valid(store):
    assert validate_dataset(store) == {"ok": True, "errors": [], "warnings": []}


def damage(data_dir, change):
    path = data_dir / "claims.json"
    data = json.loads(path.read_text())
    change(data)
    path.write_text(json.dumps(data, ensure_ascii=False))
    return codes(validate_dataset(Store(data_dir)))


@pytest.mark.parametrize(
    "change, code",
    [
        (lambda d: d["claims"][0]["edges"][0].update(source="C1-N99"), "unknown_ref"),
        (lambda d: d["claims"][0]["nodes"][1].update(locators=[]), "missing_locator"),
        (lambda d: d["claims"][0]["nodes"][1].update(type="guess"), "schema"),
        (lambda d: d["counts"].update(nodes=1), "count_mismatch"),
        (lambda d: d["counts"].update(reverseReviewedEdges=92), "count_mismatch"),
        (lambda d: d["claims"][0]["nodes"].append(d["claims"][0]["nodes"][1]), "duplicate_id"),
        (lambda d: d["sharedDependencies"][0].update(node_refs=["C9-N01"]), "unknown_ref"),
    ],
)
def test_damaged_dataset(data_dir, change, code):
    found = damage(data_dir, change)
    assert {code, "sha_mismatch"} <= found
