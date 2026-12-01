"""Tool and resource registration. Logic lives in the other modules."""

from __future__ import annotations

import functools
import json
from typing import Annotated, Any, Literal

from mcp.server.fastmcp import FastMCP
from mcp.server.fastmcp.exceptions import ToolError
from mcp.types import ToolAnnotations
from pydantic import Field

from .graph import path_to_root, traverse
from .proposals import Queue, build
from .store import FRONTIER, SCHEMA_DIR, AtlasError, Claim, Store, load_schema
from .validation import BODY_FIELDS, Report, validate_dataset, validate_proposal

_ENUMS = load_schema("claims")["$defs"]
NodeType = Literal[tuple(_ENUMS["nodeType"]["enum"])]
EdgeType = Literal[tuple(_ENUMS["edgeType"]["enum"])]
Status = Literal[tuple(_ENUMS["nodeStatus"]["enum"])]
Sensitivity = Literal[tuple(_ENUMS["sensitivity"]["enum"])]
EvidenceClass = Literal[tuple(_ENUMS["evidenceClass"]["enum"])]
Kind = Literal[tuple(load_schema("proposal")["properties"]["kind"]["enum"])]

ClaimKey = Annotated[str, Field(description="Claim slug (e.g. rubens-kurlbaum) or rootId")]
NodeRef = Annotated[str, Field(description="<claim-slug>/<node-id>, e.g. rubens-kurlbaum/C1-F01; rootId::nodeId also works")]
Limit = Annotated[int, Field(ge=1, le=100)]
Offset = Annotated[int, Field(ge=0)]
Rationale = Annotated[str, Field(description="Why this change is warranted")]
Resolving = Annotated[str, Field(description="What evidence would settle a disagreement about it")]
AuthorKind = Literal["human", "agent"]
GitHub = Annotated[str | None, Field(description="GitHub handle to credit, without the @")]
_SENSITIVITY_ORDER = _ENUMS["sensitivity"]["enum"]

READ = ToolAnnotations(readOnlyHint=True, openWorldHint=False)
WRITE = ToolAnnotations(readOnlyHint=False, destructiveHint=False, idempotentHint=False, openWorldHint=False)

INSTRUCTIONS = """Read the Claim Provenance Atlas and queue proposed changes to it.
The published dataset is read-only. Write tools create one local proposal file for a
person to review; they never change the dataset. Preparing a proposal is your job;
submitting it anywhere public is the person's. Accepted means schema-valid and checked by a
person against the source. Edges point from a dependency (source)
to the claim that depends on it (target). A frontier is a node where the audit stopped.
Give an exact source manifestation and printed locator for every assertion. If you could
not open a source, say so and do not supply a page number. Agreement is not evidence."""


def _page(rows: list, limit: int, offset: int) -> dict:
    end = offset + limit
    return {"total": len(rows), "items": rows[offset:end], "nextOffset": end if end < len(rows) else None}


def _snippet(text: str, size: int = 240) -> str:
    return text if len(text) <= size else text[: size - 3] + "..."


def _rank(needle: str, *fields: str) -> int | None:
    """Index of the first field containing the needle, or None."""
    return next((i for i, field in enumerate(fields) if needle in field.lower()), None)


def _edge_view(claim: Claim, edge: dict) -> dict:
    return {
        "ref": claim.ref(edge["id"]),
        "source": claim.ref(edge["source"]),
        "target": claim.ref(edge["target"]),
        "type": edge["type"],
        "statement": edge["statement"],
        "reviewStatus": edge["reviewStatus"],
    }


def _node_row(claim: Claim, node: dict) -> dict:
    return {"ref": claim.ref(node["id"]), "claim": claim.slug} | {
        key: node[key] for key in ("type", "status", "sensitivity", "evidenceClasses", "proposition")
    }


def _frontier_row(claim: Claim, node: dict) -> dict:
    return _node_row(claim, node) | {
        "mechanism": claim.mechanisms.get(node["id"]),
        "hasLocator": bool(node["locators"]),
    }


def _author(kind: str, name: str | None, model: str | None, github: str | None) -> dict:
    author = {"github": github, "name": name, "kind": kind, "model": model}
    return {key: value for key, value in author.items() if value is not None}


def _claim_row(claim: Claim) -> dict:
    keys = ("slug", "rootId", "title", "shortTitle", "citation", "year", "recordUrl", "counts")
    return {key: claim.raw[key] for key in keys}


def _reads(function):
    """Give the tool a fresh snapshot and turn AtlasError into a tool error."""

    @functools.wraps(function)
    def wrapper(*args, **kwargs):
        try:
            return function(*args, **kwargs)
        except AtlasError as error:
            raise ToolError(str(error)) from error

    return wrapper


def build_server() -> FastMCP:
    server = FastMCP("claim-atlas", instructions=INSTRUCTIONS)

    def read_tool(function):
        return server.tool(annotations=READ)(_reads(function))

    def write_tool(function):
        return server.tool(annotations=WRITE)(_reads(function))

    @read_tool
    def list_claims() -> dict[str, Any]:
        """List every claim with its citation, source record and counts."""
        store = Store.from_env()
        return {
            "datasetId": store.data["datasetId"],
            "methodNotice": store.data["methodNotice"],
            "hashMatchesManifest": store.sha_matches,
            "claims": [_claim_row(claim) for claim in store.claims.values()],
        }

    @read_tool
    def search_claims(
        query: str = "",
        claim: ClaimKey | None = None,
        node_type: NodeType | None = None,
        status: Status | None = None,
        sensitivity: Sensitivity | None = None,
        evidence_class: EvidenceClass | None = None,
        frontiers_only: bool = False,
        scope: Literal["nodes", "edges", "all"] = "nodes",
        sort: Literal["relevance", "depth", "sensitivity"] = "relevance",
        limit: Limit = 20,
        offset: Offset = 0,
    ) -> dict[str, Any]:
        """Search propositions, edge statements, ids and locator text (case-insensitive substring).

        The node filters (type, status, sensitivity, evidence class, frontiers) exclude edges.
        relevance: id matches, then proposition or statement, then locator text. depth: nearest
        the root first (an edge uses its target's depth). sensitivity: verdict-capable first, edges last.
        """
        store = Store.from_env()
        needle = query.strip().lower()
        chosen = [store.claim(claim)] if claim else list(store.claims.values())
        node_filtered = frontiers_only or any((node_type, status, sensitivity, evidence_class))
        hits = []  # (relevance, depth, sensitivity, row)
        for item in chosen:
            if scope in ("nodes", "all"):
                for node in item.nodes.values():
                    if frontiers_only and node["type"] != FRONTIER:
                        continue
                    if node_type and node["type"] != node_type or status and node["status"] != status:
                        continue
                    if sensitivity and node["sensitivity"] != sensitivity:
                        continue
                    if evidence_class and evidence_class not in node["evidenceClasses"]:
                        continue
                    locators = "\n".join(v for locator in node["locators"] for v in locator.values())
                    rank = _rank(needle, item.ref(node["id"]), node["proposition"], locators)
                    if rank is not None:
                        row = _node_row(item, node)
                        row["snippet"] = _snippet(row.pop("proposition"))
                        order = _SENSITIVITY_ORDER.index(node["sensitivity"])
                        hits.append((rank, node["depth"], order, {"kind": "node"} | row))
            if scope in ("edges", "all") and not node_filtered:
                for edge in item.edges.values():
                    rank = _rank(needle, item.ref(edge["id"]), edge["statement"], edge["type"])
                    if rank is not None:
                        row = _edge_view(item, edge)
                        row["snippet"] = _snippet(row.pop("statement"))
                        depth = item.nodes[edge["target"]]["depth"] if edge["target"] in item.nodes else 99
                        row = {"kind": "edge", "claim": item.slug} | row
                        hits.append((rank, depth, len(_SENSITIVITY_ORDER), row))
        column = ("relevance", "depth", "sensitivity").index(sort)
        hits.sort(key=lambda hit: hit[column])  # stable: ties keep dataset order
        return _page([hit[3] for hit in hits], limit, offset)

    @read_tool
    def get_claim(claim: ClaimKey, detail: Literal["summary", "full"] = "summary") -> dict[str, Any]:
        """Get one claim. Nodes and edges are included only with detail="full" (up to about 50 KB)."""
        item = Store.from_env().claim(claim)
        hidden = () if detail == "full" else ("nodes", "edges")
        return {key: value for key, value in item.raw.items() if key not in hidden and key != "accent"}

    @read_tool
    def get_node(ref: NodeRef) -> dict[str, Any]:
        """Get one node with its locators, edges, sensitivity mechanism and shared dependencies."""
        store = Store.from_env()
        claim, node = store.node(ref)
        path = path_to_root(claim, node["id"])
        canonical = claim.ref(node["id"])
        return _node_row(claim, node) | {
            "depth": node["depth"],
            "locators": node["locators"],
            "mechanism": claim.mechanisms.get(node["id"]),
            "dependsOn": [_edge_view(claim, edge) for edge in claim.into[node["id"]]],
            "supports": [_edge_view(claim, edge) for edge in claim.out_of[node["id"]]],
            "pathToRoot": None if path is None else [claim.ref(edge["id"]) for edge in path],
            "sharedDependencies": [r for r in store.shared(claim) if canonical in r["refs"]],
        }

    @read_tool
    def get_provenance_chain(
        ref: NodeRef,
        direction: Literal["upstream", "downstream"] = "upstream",
        max_depth: Annotated[int, Field(ge=1, le=50)] | None = None,
    ) -> dict[str, Any]:
        """Trace dependencies from a node, breadth first.

        Upstream of a root is everything the claim rests on. Downstream of a frontier is
        everything it puts at risk. truncated is true when max_depth hid further nodes.
        """
        claim, node = Store.from_env().node(ref)
        walk = traverse(claim, node["id"], direction, max_depth)
        return {
            "start": claim.ref(node["id"]),
            "direction": direction,
            "nodes": [
                {"hop": walk["hops"][node_id]} | _node_row(claim, claim.nodes[node_id]) for node_id in walk["order"]
            ],
            "edges": [_edge_view(claim, edge) for edge in walk["edges"]],
            "terminals": [claim.ref(node_id) for node_id in walk["terminals"]],
            "frontiers": [claim.ref(node_id) for node_id in walk["frontiers"]],
            "truncated": walk["truncated"],
        }

    @read_tool
    def list_frontiers(
        claim: ClaimKey | None = None,
        sensitivity: Sensitivity | None = None,
        status: Status | None = None,
    ) -> dict[str, Any]:
        """List the frontiers: the open problems, where the audit stopped."""
        store = Store.from_env()
        rows = [
            _frontier_row(item, node)
            for item in ([store.claim(claim)] if claim else store.claims.values())
            for node in item.nodes.values()
            if node["type"] == FRONTIER
            and (not sensitivity or node["sensitivity"] == sensitivity)
            and (not status or node["status"] == status)
        ]
        return {"total": len(rows), "items": rows}

    @read_tool
    def get_shared_dependencies(claim: ClaimKey | None = None) -> dict[str, Any]:
        """Get the recorded dependencies that could make evidence look more independent than it is."""
        store = Store.from_env()
        rows = store.shared(store.claim(claim) if claim else None)
        return {"total": len(rows), "items": rows}

    @read_tool
    def list_proposals(
        kind: Kind | None = None, claim: ClaimKey | None = None, limit: Limit = 20, offset: Offset = 0
    ) -> dict[str, Any]:
        """List proposals in the local queue, oldest first."""
        store = Store.from_env()
        try:
            slug = store.claim(claim).slug if claim else None
        except AtlasError:
            slug = claim  # a proposed claim is not in the dataset yet
        rows = []
        for proposal_id, document in Queue.from_env(store).documents():
            if isinstance(document, AtlasError):
                if not kind and not claim:
                    rows.append({"id": proposal_id, "error": document.message})
                continue
            target = document.get("target")
            target = target if isinstance(target, dict) else {}
            if (kind and document.get("kind") != kind) or (slug and target.get("claim") != slug):
                continue
            rows.append(
                {key: document.get(key) for key in ("id", "kind", "status", "createdAt", "author")}
                | {"target": target, "rationale": _snippet(str(document.get("rationale", "")))}
            )
        return _page(rows, limit, offset)

    @read_tool
    def get_proposal(proposal_id: str) -> dict[str, Any]:
        """Get one proposal from the local queue."""
        return Queue.from_env(Store.from_env()).get(proposal_id)

    @read_tool
    def validate(
        target: Literal["dataset", "proposal", "queue"],
        proposal: Annotated[
            dict[str, Any] | None, Field(description="A proposal body or complete proposal to dry-run; nothing is written")
        ] = None,
        proposal_id: str | None = None,
    ) -> dict[str, Any]:
        """Check the dataset, one proposal (inline or queued), or the whole queue."""
        if target == "dataset":
            try:
                return validate_dataset(Store.from_env())
            except AtlasError as error:
                report = Report()
                report.error(error.code, "data/", error.message)
                return report.as_dict()
        store = Store.from_env()
        if target == "proposal":
            if (proposal is None) == (proposal_id is None):
                raise ToolError("bad_arguments: give exactly one of proposal or proposal_id")
            if proposal_id is not None:
                return validate_proposal(store, Queue.from_env(store).get(proposal_id))
            complete = proposal if "id" in proposal else build(store, proposal, {"kind": "agent"})
            report = validate_proposal(store, complete)
            unknown = sorted(set(proposal) - set(BODY_FIELDS)) if "id" not in proposal else []
            for key in unknown:
                report["errors"].append({"code": "schema", "path": f"$.{key}", "message": "not a proposal body field"})
            return report | {"ok": not report["errors"]}
        report = Report()
        documents = Queue.from_env(store).documents()
        for proposal_id, document in documents:
            if isinstance(document, AtlasError):
                report.error(document.code, proposal_id, document.message)
                continue
            result = validate_proposal(store, document)
            if document.get("id") != proposal_id:
                report.error("id_mismatch", proposal_id, "the id inside the file differs from its name")
            for level, add in (("errors", report.error), ("warnings", report.warn)):
                for entry in result[level]:
                    add(entry["code"], f"{proposal_id}:{entry['path']}", entry["message"])
        return report.as_dict() | {"checked": len(documents)}

    def submit(kind, target, payload, rationale, resolving_evidence, author):
        store = Store.from_env()
        body = {
            "kind": kind,
            "target": target,
            "payload": payload,
            "rationale": rationale,
            "resolvingEvidence": resolving_evidence,
        }
        return Queue.from_env(store).submit(store, body, author)

    @write_tool
    def propose_claim(
        slug: str,
        title: str,
        citation: str,
        record_url: str,
        year: int,
        root_claim: str,
        rationale: Rationale,
        resolving_evidence: Resolving,
        nodes: Annotated[
            list[dict[str, Any]] | None, Field(description="Nodes with proposal-local ids such as $n1; see atlas://schema/proposal")
        ] = None,
        edges: Annotated[
            list[dict[str, Any]] | None, Field(description="Edges between $root and the proposal-local ids")
        ] = None,
        author_name: str | None = None,
        author_kind: AuthorKind = "agent",
        author_model: str | None = None,
        author_github: GitHub = None,
    ) -> dict[str, Any]:
        """Queue a proposal for a new claim, optionally with a first graph under it."""
        payload = {
            "slug": slug,
            "title": title,
            "citation": citation,
            "recordUrl": record_url,
            "year": year,
            "rootClaim": root_claim,
        }
        if nodes is not None:
            payload["nodes"] = nodes
        if edges is not None:
            payload["edges"] = edges
        return submit(
            "new_claim",
            {"claim": slug},
            payload,
            rationale,
            resolving_evidence,
            _author(author_kind, author_name, author_model, author_github),
        )

    @write_tool
    def propose_node(
        claim: ClaimKey,
        node: Annotated[
            dict[str, Any],
            Field(description="type, proposition, status, evidenceClasses, sensitivity, locators; no id or depth"),
        ],
        edges: Annotated[
            list[dict[str, Any]],
            Field(description='At least one {source, target, type, statement}; write the new node as "$new"'),
        ],
        rationale: Rationale,
        resolving_evidence: Resolving,
        author_name: str | None = None,
        author_kind: AuthorKind = "agent",
        author_model: str | None = None,
        author_github: GitHub = None,
    ) -> dict[str, Any]:
        """Queue a proposal for a new node attached to an existing claim graph."""
        target = {"claim": Store.from_env().claim(claim).slug}
        payload = {"node": node, "edges": edges}
        return submit(
            "new_node",
            target,
            payload,
            rationale,
            resolving_evidence,
            _author(author_kind, author_name, author_model, author_github),
        )

    @write_tool
    def add_edge(
        claim: ClaimKey,
        source: Annotated[str, Field(description="Node id of the dependency, e.g. C1-N05")],
        target: Annotated[str, Field(description="Node id that depends on it, e.g. C1-ROOT")],
        type: EdgeType,
        statement: str,
        rationale: Rationale,
        resolving_evidence: Resolving,
        author_name: str | None = None,
        author_kind: AuthorKind = "agent",
        author_model: str | None = None,
        author_github: GitHub = None,
    ) -> dict[str, Any]:
        """Queue a proposal for a new dependency edge between two existing nodes of one claim."""
        payload = {"source": source, "target": target, "type": type, "statement": statement}
        return submit(
            "new_edge",
            {"claim": Store.from_env().claim(claim).slug},
            payload,
            rationale,
            resolving_evidence,
            _author(author_kind, author_name, author_model, author_github)
        )

    @write_tool
    def add_source(
        ref: NodeRef,
        source_id: str,
        manifestation: Annotated[str, Field(description="The exact edition or copy consulted")],
        locator: Annotated[str, Field(description="Printed page, table, figure or section")],
        support_scope: Annotated[str, Field(description="What this passage supports, and no more")],
        rationale: Rationale,
        resolving_evidence: Resolving,
        author_name: str | None = None,
        author_kind: AuthorKind = "agent",
        author_model: str | None = None,
        author_github: GitHub = None,
    ) -> dict[str, Any]:
        """Queue a proposal to add a source locator to an existing node."""
        claim, node = Store.from_env().node(ref)
        payload = {
            "sourceId": source_id,
            "manifestation": manifestation,
            "locator": locator,
            "supportScope": support_scope,
        }
        return submit(
            "new_source",
            {"claim": claim.slug, "nodeId": node["id"]},
            payload,
            rationale,
            resolving_evidence,
            _author(author_kind, author_name, author_model, author_github)
        )

    @write_tool
    def propose_challenge(
        ref: Annotated[str, Field(description="Node or edge ref, e.g. rubens-kurlbaum/C1-F01 or rubens-kurlbaum/C1-E01")],
        aspect: Literal["node", "edge", "frontier", "wording"],
        statement: Annotated[str, Field(description="What is wrong or unsupported")],
        rationale: Rationale,
        resolving_evidence: Resolving,
        proposed_change: Annotated[
            dict[str, Any] | None, Field(description="Partial node or edge fields, e.g. a new status")
        ] = None,
        author_name: str | None = None,
        author_kind: AuthorKind = "agent",
        author_model: str | None = None,
        author_github: GitHub = None,
    ) -> dict[str, Any]:
        """Queue a challenge to a node, edge, frontier or wording."""
        store = Store.from_env()
        try:
            claim, item = store.edge(ref)
            target = {"claim": claim.slug, "edgeId": item["id"]}
        except AtlasError:
            claim, item = store.node(ref)
            target = {"claim": claim.slug, "nodeId": item["id"]}
        payload: dict[str, Any] = {"aspect": aspect, "statement": statement}
        if proposed_change is not None:
            payload["proposedChange"] = proposed_change
        return submit(
            "challenge",
            target,
            payload,
            rationale,
            resolving_evidence,
            _author(author_kind, author_name, author_model, author_github),
        )

    @server.resource("atlas://schema/claims", mime_type="application/json")
    def claims_schema() -> str:
        """JSON Schema of data/claims.json."""
        return (SCHEMA_DIR / "claims.schema.json").read_text(encoding="utf-8")

    @server.resource("atlas://schema/proposal", mime_type="application/json")
    def proposal_schema() -> str:
        """JSON Schema of a proposal."""
        return (SCHEMA_DIR / "proposal.schema.json").read_text(encoding="utf-8")

    @server.resource("atlas://method", mime_type="text/plain")
    def method() -> str:
        """Method note: edge direction, notice and vocabularies."""
        store = Store.from_env()
        names = ("nodeType", "edgeType", "nodeStatus", "sensitivity", "evidenceClass")
        vocabularies = {name: _ENUMS[name]["enum"] for name in names}
        return "\n".join(
            [
                INSTRUCTIONS,
                f"Edge direction: {store.data['edgeDirection']}.",
                store.data["methodNotice"],
                json.dumps(vocabularies, indent=2),
            ]
        )

    return server


def main() -> None:
    build_server().run("stdio")


if __name__ == "__main__":
    main()
