"""Structure checks come from the JSON Schema files; everything else is here."""

from __future__ import annotations

import json
import re
from collections import Counter

from jsonschema import Draft202012Validator

from .store import FRONTIER, AtlasError, Claim, Store, load_schema

# Same patterns as tests/validate_public_export.py; a test keeps them in step.
FORBIDDEN = {
    "local path": r"/(?:home|Users|root)/",
    "private PDF path": r"sources/pdfs/",
    "command center": r"\bccq_[A-Za-z0-9_]+\b",
    "message id": r"\bmsg_[A-Za-z0-9_]+\b",
    "session metadata": r"session[_ -]?id",
    "credential": r"sk-[A-Za-z0-9_-]{20,}|Bearer\s+[A-Za-z0-9._-]{20,}",
    "cookie": r"\bcookie\b",
}
NODE_FIELDS = {"type", "proposition", "status", "evidenceClasses", "sensitivity", "locators"}
EDGE_FIELDS = {"type", "source", "target", "statement"}
BODY_FIELDS = ("kind", "target", "payload", "rationale", "resolvingEvidence")


class Report:
    def __init__(self):
        self.errors: list[dict] = []
        self.warnings: list[dict] = []

    def error(self, code: str, path: str, message: str) -> None:
        self.errors.append({"code": code, "path": path, "message": message})

    def warn(self, code: str, path: str, message: str) -> None:
        self.warnings.append({"code": code, "path": path, "message": message})

    def as_dict(self) -> dict:
        return {"ok": not self.errors, "errors": self.errors, "warnings": self.warnings}


def check_schema(instance, name: str, report: Report) -> None:
    validator = Draft202012Validator(load_schema(name))
    for error in sorted(validator.iter_errors(instance), key=lambda e: [str(p) for p in e.absolute_path]):
        message = error.message if len(error.message) <= 300 else error.message[:300] + "..."
        report.error("schema", error.json_path, message)


def check_forbidden(instance, report: Report) -> None:
    text = json.dumps(instance, ensure_ascii=False)
    for label, pattern in FORBIDDEN.items():
        if re.search(pattern, text, re.I):
            report.error("forbidden_content", "$", f"contains forbidden content: {label}")


def _has_cycle(edges: list[tuple[str, str]]) -> bool:
    out: dict[str, set[str]] = {}
    indegree: Counter = Counter()
    for source, target in edges:
        if target not in out.setdefault(source, set()):
            out[source].add(target)
            indegree[target] += 1
        out.setdefault(target, set())
    ready = [node for node in out if not indegree[node]]
    seen = 0
    while ready:
        seen += 1
        for target in out[ready.pop()]:
            indegree[target] -= 1
            if not indegree[target]:
                ready.append(target)
    return seen != len(out)


# --- dataset ---------------------------------------------------------------


def validate_dataset(store: Store) -> dict:
    report = Report()
    data = store.data
    check_schema(data, "claims", report)
    check_forbidden(data, report)
    if not store.sha_matches:
        report.error("sha_mismatch", "data/claims.json", "SHA-256 differs from export-manifest.json")
    if data["datasetId"] != store.manifest.get("datasetId"):
        report.error("dataset_id_mismatch", "$.datasetId", "datasetId differs from export-manifest.json")
    if report.errors and any(e["code"] == "schema" for e in report.errors):
        return report.as_dict()  # semantic checks assume the shape
    totals = Counter()
    if len(store.claims) != len(data["claims"]):
        report.error("duplicate_id", "$.claims", "claim slugs are not unique")
    for index, raw in enumerate(data["claims"]):
        claim = Claim(raw)
        path = f"$.claims[{index}]"
        _check_claim(claim, path, report)
        totals.update(claims=1, nodes=len(raw["nodes"]), edges=len(raw["edges"]))
        totals["frontiers"] += sum(n["type"] == FRONTIER for n in raw["nodes"])
        # Reverse review covered every edge that does not start at a frontier.
        totals["reverseReviewedEdges"] += sum(
            claim.nodes.get(e["source"], {}).get("type") != FRONTIER for e in raw["edges"]
        )
    for key in ("claims", "nodes", "edges", "frontiers", "reverseReviewedEdges"):
        if data["counts"][key] != totals[key]:
            report.error("count_mismatch", f"$.counts.{key}", f"says {data['counts'][key]}, found {totals[key]}")
    for index, record in enumerate(data["sharedDependencies"]):
        path = f"$.sharedDependencies[{index}]"
        try:
            store.shared_node_refs(record)
        except AtlasError as error:
            report.error(error.code, path, error.message)
        for root_id in record["dependent_root_ids"]:
            if root_id not in store.by_root:
                report.error("unknown_claim", path, f"unknown rootId {root_id!r}")
    return report.as_dict()


def _check_claim(claim: Claim, path: str, report: Report) -> None:
    raw = claim.raw
    if len(claim.nodes) != len(raw["nodes"]) or len(claim.edges) != len(raw["edges"]):
        report.error("duplicate_id", path, "node or edge ids are not unique")
    frontiers = [n["id"] for n in raw["nodes"] if n["type"] == FRONTIER]
    found = {
        "nodes": len(raw["nodes"]),
        "edges": len(raw["edges"]),
        "frontiers": len(frontiers),
        "verdictCapableFrontiers": sum(claim.nodes[f]["sensitivity"] == "verdict_capable" for f in frontiers),
    }
    for key, value in found.items():
        if raw["counts"][key] != value:
            report.error("count_mismatch", f"{path}.counts.{key}", f"says {raw['counts'][key]}, found {value}")
    if raw["frontierSummary"]["count"] != len(frontiers):
        report.error("count_mismatch", f"{path}.frontierSummary.count", f"found {len(frontiers)} frontiers")
    for node in raw["nodes"]:
        if node["type"] != FRONTIER and not node["locators"]:
            report.error("missing_locator", f"{path}.nodes[{node['id']}]", "non-frontier node has no locator")
    pairs = set()
    for edge in raw["edges"]:
        where = f"{path}.edges[{edge['id']}]"
        for end in ("source", "target"):
            if edge[end] not in claim.nodes:
                report.error("unknown_ref", where, f"{end} {edge[end]!r} is not a node of this claim")
        if edge["source"] == edge["target"]:
            report.error("self_loop", where, "edge connects a node to itself")
        key = (edge["source"], edge["target"], edge["type"])
        if key in pairs:
            report.error("duplicate_edge", where, "repeats an existing edge")
        pairs.add(key)
    for key, items in raw["sensitivitySummary"].items():
        for item in items:
            if item["node_id"] not in claim.nodes:
                report.error("unknown_ref", f"{path}.sensitivitySummary.{key}", f"unknown node {item['node_id']!r}")
    if _has_cycle([(e["source"], e["target"]) for e in raw["edges"]]):
        report.warn("cycle", path, "the dependency edges contain a cycle")


# --- proposals -------------------------------------------------------------


def validate_proposal(store: Store, proposal: dict) -> dict:
    """Validate a complete proposal document (body plus server-filled fields)."""
    report = Report()
    check_schema(proposal, "proposal", report)
    check_forbidden(proposal, report)
    if any(e["code"] == "schema" for e in report.errors):
        return report.as_dict()
    if proposal["id"].split("-", 1)[1].rsplit("-", 1)[0].replace("-", "_") != proposal["kind"]:
        report.error("id_kind_mismatch", "$.id", "the id names a different kind")
    if proposal["base"]["datasetId"] != store.data["datasetId"]:
        report.error("dataset_id_mismatch", "$.base.datasetId", "written against a different dataset")
    elif proposal["base"]["claimsJsonSha256"] != store.sha256:
        report.warn("stale_base", "$.base.claimsJsonSha256", "written against another version of claims.json")
    if not store.sha_matches:
        report.error("sha_mismatch", "data/claims.json", "local claims.json differs from its manifest")
    if proposal["kind"] == "new_claim":
        _check_new_claim(store, proposal, report)
        return report.as_dict()
    claim = store.claims.get(proposal["target"]["claim"])
    if not claim:
        report.error("unknown_claim", "$.target.claim", f"no claim {proposal['target']['claim']!r}")
        return report.as_dict()
    checks = {
        "new_node": _check_new_node,
        "new_edge": _check_new_edge,
        "new_source": _check_new_source,
        "challenge": _check_challenge,
    }
    checks[proposal["kind"]](claim, proposal, report)
    return report.as_dict()


def _check_node(node: dict, path: str, report: Report) -> None:
    if node["type"] == "root_claim":
        report.error("root_not_allowed", f"{path}.type", "a root claim is proposed with kind new_claim")
    if node["type"] != FRONTIER and not node["locators"]:
        report.error("missing_locator", f"{path}.locators", "a non-frontier node needs at least one locator")
    seen = set()
    for locator in node["locators"]:
        key = tuple(sorted(locator.items()))
        if key in seen:
            report.error("duplicate_locator", f"{path}.locators", "the same locator appears twice")
        seen.add(key)


def _check_edges(edges: list[dict], known: set[str], existing: list[dict], path: str, report: Report) -> None:
    triples = {(e["source"], e["target"], e["type"]) for e in existing}
    pairs = {(e["source"], e["target"]) for e in existing}
    sound = True
    for index, edge in enumerate(edges):
        where = f"{path}[{index}]" if path.endswith("edges") else path
        for end in ("source", "target"):
            if edge[end] not in known:
                sound = False
                report.error("unknown_ref", f"{where}.{end}", f"{edge[end]!r} is not a node of this claim")
        if edge["source"] == edge["target"]:
            sound = False
            report.error("self_loop", where, "an edge cannot connect a node to itself")
        triple = (edge["source"], edge["target"], edge["type"])
        if triple in triples:
            report.error("duplicate_edge", where, "this edge already exists")
        elif triple[:2] in pairs:
            report.warn("parallel_edge", where, "these nodes are already joined by an edge of another type")
        triples.add(triple)
        pairs.add(triple[:2])
    if sound and edges and _has_cycle(list(pairs)):
        report.warn("cycle", path, "the resulting graph would contain circular support")


def _check_new_claim(store: Store, proposal: dict, report: Report) -> None:
    payload = proposal["payload"]
    if payload["slug"] != proposal["target"]["claim"]:
        report.error("target_mismatch", "$.target.claim", "must equal payload.slug")
    if payload["slug"] in store.claims:
        report.error("id_collision", "$.payload.slug", f"claim {payload['slug']!r} already exists")
    nodes, edges = payload.get("nodes", []), payload.get("edges", [])
    ids = [node["id"] for node in nodes]
    if len(ids) != len(set(ids)):
        report.error("id_collision", "$.payload.nodes", "proposal-local ids are not unique")
    for index, node in enumerate(nodes):
        _check_node(node, f"$.payload.nodes[{index}]", report)
    _check_edges(edges, {"$root", *ids}, [], "$.payload.edges", report)
    joined = {end for e in edges for end in (e["source"], e["target"])}
    for node_id in ids:
        if node_id not in joined:
            report.error("unattached_node", "$.payload.nodes", f"{node_id} is not connected by any edge")


def _check_new_node(claim: Claim, proposal: dict, report: Report) -> None:
    payload = proposal["payload"]
    _check_node(payload["node"], "$.payload.node", report)
    for index, edge in enumerate(payload["edges"]):
        if "$new" not in (edge["source"], edge["target"]):
            report.error("unattached_edge", f"$.payload.edges[{index}]", "every edge must join $new to an existing node")
    _check_edges(payload["edges"], {"$new", *claim.nodes}, claim.raw["edges"], "$.payload.edges", report)
    if not any(edge["source"] == "$new" for edge in payload["edges"]):
        report.warn("nothing_depends_on_it", "$.payload.edges", "no existing node would depend on the new node")


def _check_new_edge(claim: Claim, proposal: dict, report: Report) -> None:
    _check_edges([proposal["payload"]], set(claim.nodes), claim.raw["edges"], "$.payload", report)


def _target_node(claim: Claim, proposal: dict, report: Report) -> dict | None:
    node = claim.nodes.get(proposal["target"].get("nodeId", ""))
    if not node:
        report.error("unknown_ref", "$.target.nodeId", f"no node {proposal['target'].get('nodeId')!r}")
    return node


def _check_new_source(claim: Claim, proposal: dict, report: Report) -> None:
    node = _target_node(claim, proposal, report)
    if node and proposal["payload"] in node["locators"]:
        report.error("duplicate_locator", "$.payload", "the node already carries this locator")


def _check_challenge(claim: Claim, proposal: dict, report: Report) -> None:
    target, payload = proposal["target"], proposal["payload"]
    aspect, change = payload["aspect"], payload.get("proposedChange", {})
    if "edgeId" in target:
        edge = claim.edges.get(target["edgeId"])
        if not edge:
            report.error("unknown_ref", "$.target.edgeId", f"no edge {target['edgeId']!r}")
        if aspect not in ("edge", "wording"):
            report.error("aspect_mismatch", "$.payload.aspect", f"aspect {aspect!r} needs a node target")
        allowed, type_enum = EDGE_FIELDS, "edgeType"
        if edge and change:
            merged = {**edge, **{k: v for k, v in change.items() if k in EDGE_FIELDS}}
            others = [e for e in claim.raw["edges"] if e["id"] != edge["id"]]
            _check_edges([merged], set(claim.nodes), others, "$.payload.proposedChange", report)
    else:
        node = _target_node(claim, proposal, report)
        if aspect == "edge":
            report.error("aspect_mismatch", "$.payload.aspect", "aspect 'edge' needs an edge target")
        if aspect == "frontier" and node and node["type"] != FRONTIER:
            report.error("aspect_mismatch", "$.payload.aspect", "the target node is not a frontier")
        allowed, type_enum = NODE_FIELDS, "nodeType"
        if node and change:
            merged = {**node, **{k: v for k, v in change.items() if k in NODE_FIELDS}}
            if merged["type"] != "root_claim" or node["type"] != "root_claim":
                _check_node(merged, "$.payload.proposedChange", report)
    extra = sorted(set(change) - allowed)
    if extra:
        report.error("wrong_fields", "$.payload.proposedChange", f"not fields of the target: {', '.join(extra)}")
    if "type" in change and change["type"] not in load_schema("proposal")["$defs"][type_enum]["enum"]:
        report.error("schema", "$.payload.proposedChange.type", f"{change['type']!r} is not a known {type_enum}")
