import asyncio
import json

import pytest
from conftest import EDGE, LOCATOR, NODE, body, digest
from mcp.shared.memory import create_connected_server_and_client_session

from claim_atlas_mcp.server import build_server

READ = {
    "list_claims", "search_claims", "get_claim", "get_node", "get_provenance_chain", "list_frontiers",
    "get_shared_dependencies", "list_proposals", "get_proposal", "validate",
}  # fmt: skip
WRITE = {"propose_claim", "propose_node", "add_edge", "add_source", "propose_challenge"}
WHY = {"rationale": "Because.", "resolving_evidence": "A table."}


@pytest.fixture
def call(env):
    """Call tools through the SDK's in-memory client. Each value is (is_error, result)."""

    def run(*calls):
        async def main():
            results = []
            async with create_connected_server_and_client_session(build_server()) as client:
                for name, arguments in calls:
                    reply = await client.call_tool(name, arguments)
                    results.append((reply.isError, reply.structuredContent if not reply.isError else reply.content[0].text))
            return results

        return asyncio.run(main())

    return run


def ok(call, name, **arguments):
    ((is_error, result),) = call((name, arguments))
    assert not is_error, result
    return result


def fails(call, name, **arguments):
    ((is_error, result),) = call((name, arguments))
    assert is_error
    return result


def test_tools_resources_and_annotations(env):
    async def main():
        async with create_connected_server_and_client_session(build_server()) as client:
            tools = {tool.name: tool for tool in (await client.list_tools()).tools}
            uris = {str(r.uri) for r in (await client.list_resources()).resources}
            texts = [(await client.read_resource(uri)).contents[0].text for uri in sorted(uris)]
            return tools, uris, texts

    tools, uris, texts = asyncio.run(main())
    assert set(tools) == READ | WRITE
    for name, tool in tools.items():
        assert tool.description
        assert tool.annotations.readOnlyHint is (name in READ)
        assert tool.annotations.openWorldHint is False
    assert uris == {"atlas://schema/claims", "atlas://schema/proposal", "atlas://method"}
    assert "dependency → dependent claim" in texts[0]
    assert all(json.loads(text)["$schema"] for text in texts[1:])


def test_list_and_get(call):
    claims = ok(call, "list_claims")
    assert claims["hashMatchesManifest"] and len(claims["claims"]) == 3
    summary = ok(call, "get_claim", claim="rubens-kurlbaum")
    assert "nodes" not in summary and summary["counts"]["nodes"] == 38
    assert len(ok(call, "get_claim", claim=summary["rootId"], detail="full")["nodes"]) == 38
    node = ok(call, "get_node", ref="rubens-kurlbaum/C1-N28")
    assert node["mechanism"] and node["pathToRoot"]
    assert [r["canonical_dependency_id"] for r in node["sharedDependencies"]] == ["SD-RK-OBSERVATION-SET"]
    assert "unknown_ref" in fails(call, "get_node", ref="rubens-kurlbaum/C9-N01")


def test_search(call):
    everything = ok(call, "search_claims", scope="all", limit=100)
    assert everything["total"] == 224 and everything["nextOffset"] == 100
    last = ok(call, "search_claims", scope="all", limit=100, offset=200)
    assert len(last["items"]) == 24 and last["nextOffset"] is None
    assert ok(call, "search_claims", frontiers_only=True)["total"] == 24
    assert ok(call, "search_claims", frontiers_only=True, sensitivity="verdict_capable")["total"] == 15
    assert ok(call, "search_claims", scope="all", status="reproduced")["total"] == 15
    assert ok(call, "search_claims", query="TABELLE iii", claim="rubens-kurlbaum")["total"] > 0
    assert ok(call, "search_claims", query="c1-e01", scope="edges")["items"][0]["ref"] == "rubens-kurlbaum/C1-E01"
    assert ok(call, "search_claims", query="no such words")["total"] == 0
    assert ok(call, "search_claims", claim="rubens-kurlbaum", evidence_class="REC")["total"] == 5
    first = ok(call, "search_claims", query="c1-n28", sort="relevance")["items"][0]
    assert first["ref"] == "rubens-kurlbaum/C1-N28"
    order = ["verdict_capable", "precision_only", "interpretation_only", "unknown"]
    found = [row["sensitivity"] for row in ok(call, "search_claims", sort="sensitivity", limit=100)["items"]]
    assert found == sorted(found, key=order.index)
    by_depth = ok(call, "search_claims", sort="depth", limit=3)["items"]
    assert [row["type"] for row in by_depth] == ["root_claim"] * 3
    for arguments in ({"limit": 0}, {"limit": 1000}, {"node_type": "guess"}, {"claim": "nope"}):
        fails(call, "search_claims", **arguments)


def test_chain_frontiers_shared(call):
    chain = ok(call, "get_provenance_chain", ref="rubens-kurlbaum/C1-ROOT")
    assert len(chain["nodes"]) == 38 and len(chain["frontiers"]) == 8
    down = ok(call, "get_provenance_chain", ref="rubens-kurlbaum/C1-F04", direction="downstream")
    assert down["terminals"] == ["rubens-kurlbaum/C1-ROOT"]
    assert ok(call, "get_provenance_chain", ref="rubens-kurlbaum", max_depth=1)["truncated"]
    assert ok(call, "list_frontiers")["total"] == 24
    assert ok(call, "list_frontiers", claim="donadi-collapse", sensitivity="verdict_capable")["total"] == 5
    assert ok(call, "get_shared_dependencies", claim="grangier-anticorrelation")["total"] == 2


def test_every_write_tool(call, env):
    before = digest(env / "data")
    new = {"source": "$new", "target": "C1-ROOT", "type": "measured_by", "statement": "s"}
    results = call(
        ("add_edge", {"claim": "rubens-kurlbaum", **EDGE, **WHY}),
        ("propose_node", {"claim": "rubens-kurlbaum", "node": NODE, "edges": [new], **WHY}),
        ("add_source", {"ref": "rubens-kurlbaum/C1-F01", "source_id": "S", "manifestation": "m", "locator": "p. 1", "support_scope": "x", **WHY}),
        ("propose_challenge", {"ref": "rubens-kurlbaum/C1-E01", "aspect": "edge", "statement": "s", **WHY}),
        ("propose_challenge", {"ref": "rubens-kurlbaum/C1-F01", "aspect": "frontier", "statement": "s", "proposed_change": {"status": "unresolved"}, **WHY}),
        ("propose_claim", {"slug": "new-claim", "title": "T", "citation": "C", "record_url": "https://doi.org/10.1/x", "year": 1999, "root_claim": "R", "author_name": "A", "author_kind": "human", "author_github": "a-b", **WHY}),
    )  # fmt: skip
    assert all(not error and result["written"] for error, result in results), results
    assert len(list((env / "proposals").iterdir())) == 6
    assert ok(call, "list_proposals")["total"] == 6
    assert ok(call, "list_proposals", kind="challenge", limit=1)["nextOffset"] == 1
    assert ok(call, "list_proposals", claim="new-claim")["total"] == 1
    assert ok(call, "get_proposal", proposal_id=results[5][1]["id"])["author"] == {"github": "a-b", "name": "A", "kind": "human"}
    assert ok(call, "validate", target="queue") == {"ok": True, "errors": [], "warnings": [], "checked": 6}
    assert ok(call, "validate", target="proposal", proposal_id=results[0][1]["id"])["ok"]
    assert digest(env / "data") == before


def test_each_write_tool_rejects(call, env):
    long = {"rationale": "x" * 3001, "resolving_evidence": "e"}
    results = call(
        ("add_edge", {"claim": "rubens-kurlbaum", **(EDGE | {"source": "C1-N99"}), **WHY}),
        ("propose_node", {"claim": "rubens-kurlbaum", "node": NODE, "edges": [], **WHY}),
        ("add_source", {"ref": "rubens-kurlbaum/C1-F01", "source_id": "S", "manifestation": "m", "locator": "p. 1", "support_scope": "x", **long}),
        ("propose_challenge", {"ref": "rubens-kurlbaum/C1-N01", "aspect": "frontier", "statement": "s", **WHY}),
        ("propose_claim", {"slug": "Bad Slug", "title": "T", "citation": "C", "record_url": "https://x", "year": 1999, "root_claim": "R", **WHY}),
    )  # fmt: skip
    for error, result in results:
        assert not error and not result["written"] and result["validation"]["errors"]
    assert "unknown_ref" in fails(call, "add_source", ref="rubens-kurlbaum/C9-N1", source_id="S", manifestation="m", locator="p", support_scope="x", **WHY)
    _, bad_handle = call(
        ("add_edge", {"claim": "rubens-kurlbaum", **EDGE, **WHY, "author_kind": "human", "author_github": "@x"}),
        ("list_claims", {}),
    )[0]
    assert not bad_handle["written"]
    assert not (env / "proposals").exists()


def test_validate_dry_run(call, env):
    assert ok(call, "validate", target="dataset") == {"ok": True, "errors": [], "warnings": []}
    good = body("new_source", LOCATOR, {"nodeId": "C1-F01"})
    assert ok(call, "validate", target="proposal", proposal=good)["ok"]
    assert not ok(call, "validate", target="proposal", proposal=good | {"extra": 1})["ok"]
    assert not ok(call, "validate", target="proposal", proposal={})["ok"]
    assert not ok(call, "validate", target="proposal", proposal={"id": "x"})["ok"]
    fails(call, "validate", target="proposal")
    fails(call, "validate", target="proposal", proposal=good, proposal_id="x")
    assert "bad_id" in fails(call, "get_proposal", proposal_id="../../data/claims")
    assert ok(call, "list_proposals")["total"] == 0
    assert not (env / "proposals").exists()


def test_validate_reports_an_unreadable_dataset(call, env):
    (env / "data/claims.json").write_text("{")
    assert ok(call, "validate", target="dataset")["errors"][0]["code"] == "dataset_unreadable"
    assert "dataset_unreadable" in fails(call, "list_claims")


def test_reads_leave_the_dataset_and_queue_alone(call, env):
    before = digest(env / "data")
    for name in ("list_claims", "search_claims", "list_frontiers", "get_shared_dependencies", "list_proposals"):
        ok(call, name)
    ok(call, "get_node", ref="rubens-kurlbaum")
    ok(call, "get_provenance_chain", ref="rubens-kurlbaum")
    assert digest(env / "data") == before and not (env / "proposals").exists()
