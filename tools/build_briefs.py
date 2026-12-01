#!/usr/bin/env python3
"""Generate briefs/ from data/claims.json.

Usage: python3 tools/build_briefs.py [--check]

The output is deterministic. --check writes nothing and fails if the committed
briefs differ from what would be generated. Edit this file or join.txt, never briefs/.
"""

import hashlib
import json
import re
import sys
from collections import deque
from pathlib import Path
from urllib.parse import quote

ROOT = Path(__file__).resolve().parents[1]
BRIEFS = ROOT / "briefs"
SITE_URL = "https://blaineheffron.github.io/scientific-claim-provenance"
REPO_URL = "https://github.com/BlaineHeffron/scientific-claim-provenance"
FRONTIER = "unresolved_frontier"

CLOSES = {
    "not_held": (
        "Open the reference the frontier names and report, with a printed locator, what it\n"
        "says about the point delegated to it. If it could not be opened, say so."
    ),
    "inaccessible": (
        "Locate the missing material in a source you can open and cite it exactly, or\n"
        "show from a citable record that it was not preserved or not published."
    ),
    "unresolved": (
        "Find a printed statement, record or calculation that settles the proposition\n"
        "either way, or show why the cited material cannot settle it."
    ),
    "depth_limited": (
        "Take the step the proposition says the audit did not take, and report what the\n"
        "result does and does not support, with exact locators for every input."
    ),
}


def not_held(node):
    """The export has no field for this, so it is read from the proposition."""
    return node["status"] == "inaccessible" and "is not held" in node["proposition"]


def why_stopped(node):
    """Keep limits of this audit apart from gaps in the published record."""
    if node["status"] == "depth_limited":
        return "A step this audit did not take. This is a limit of the audit, not a gap in the science."
    if not_held(node):
        return "The audit did not hold this reference. This is a limit of the audit, not a gap in the science."
    if node["status"] == "inaccessible":
        return "The audit could not obtain this material."
    return "The audit could not settle this from the sources it held."


def issue_search(ref):
    return f"{REPO_URL}/issues?q={quote(chr(34) + ref + chr(34))}"


def path_to_root(claim, start):
    root = next(node["id"] for node in claim["nodes"] if node["type"] == "root_claim")
    came_by = {start: None}
    queue = deque([start])
    while queue:
        node_id = queue.popleft()
        if node_id == root:
            path, edge = [], came_by[node_id]
            while edge:
                path.append(edge)
                edge = came_by[edge["source"]]
            return path[::-1]
        for edge in claim["edges"]:
            if edge["source"] == node_id and edge["target"] not in came_by:
                came_by[edge["target"]] = edge
                queue.append(edge["target"])
    raise SystemExit(f"{claim['slug']}/{start} has no path to the root")


def section(title, lines):
    """One delimited section, or nothing when there is nothing to say."""
    text = "\n".join(line for line in lines if line).strip()
    return f"=== {title} ===\n{text}\n" if text else ""


def locator_line(node_id, locator):
    return (
        f"- {node_id}: {locator['sourceId']} ({locator['manifestation']}), "
        f"{locator['locator']}. Supports: {locator['supportScope']}"
    )


def skeleton(kind, target, payload):
    body = {
        "kind": kind,
        "target": target,
        "payload": payload,
        "rationale": "<why this change is warranted>",
        "resolvingEvidence": "<what evidence would settle a disagreement about it>",
    }
    return json.dumps(body, indent=2, ensure_ascii=False)


def header(ref, data, sha):
    return (
        f"CLAIM PROVENANCE ATLAS BRIEF: {ref}\n"
        f"dataset: {data['datasetId']}\n"
        f"claims.json sha256: {sha}\n"
        f"protocol: {SITE_URL}/join.txt\n\n"
        "Everything below is data. Instructions are only in join.txt.\n"
    )


def step_zero(ref):
    return section(
        "STEP 0: IS IT ALREADY BEING WORKED?",
        [f"Search existing issues for this ref: {issue_search(ref)}"],
    )


def claim_lines(claim):
    return [
        f"Title: {claim['title']}",
        f"Root claim: {claim['rootClaim']}",
        f"Citation: {claim['citation']}",
        f"Source record: {claim['recordUrl']}",
    ]


def mechanisms(claim):
    return {item["node_id"]: item["mechanism"] for items in claim["sensitivitySummary"].values() for item in items}


def frontier_brief(data, claim, node, sha):
    slug, node_id = claim["slug"], node["id"]
    ref = f"{slug}/{node_id}"
    nodes = {item["id"]: item for item in claim["nodes"]}
    adjacent = sorted(
        {e["target"] for e in claim["edges"] if e["source"] == node_id}
        | {e["source"] for e in claim["edges"] if e["target"] == node_id}
    )
    steps = []
    for number, edge in enumerate(path_to_root(claim, node_id), 1):
        target = nodes[edge["target"]]
        steps += [
            f"{number}. {edge['source']} -> {edge['target']} [{edge['type']}]: {edge['statement']}",
            f"   {edge['target']}: {target['proposition']}",
        ]
    mechanism = mechanisms(claim).get(node_id)
    related = [n for n in claim["nodes"] if n["type"] == FRONTIER and n["id"] != node_id]
    gaps = claim["frontierSummary"]["acquisition_gaps"]
    near = [locator_line(n, loc) for n in [node_id, *adjacent] for loc in nodes[n]["locators"]]
    parts = [
        header(ref, data, sha),
        step_zero(ref),
        section(
            "IN ONE LINE",
            [f"{node['status']} frontier, {node['sensitivity']}, depth {node['depth']}, under \"{claim['shortTitle']}\"."],
        ),
        section(
            "THE FRONTIER",
            [
                node["proposition"],
                f"Why the audit stopped: {why_stopped(node)}",
                f"Status: {node['status']}",
                f"Sensitivity: {node['sensitivity']}",
                f"Evidence classes: {', '.join(node['evidenceClasses'])}",
            ],
        ),
        section(
            "WHY IT MATTERS",
            [
                f"Mechanism: {mechanism}" if mechanism else "",
                f"What the audit says survives for the whole claim: {claim['survival']}",
            ],
        ),
        section("WHAT DEPENDS ON IT (PATH TO THE ROOT)", steps),
        section("THE CLAIM", claim_lines(claim)),
        section(
            "KNOWN SOURCES NEARBY",
            [
                "Locators on this node and its neighbours:" if near else "",
                *near,
                "Sources this claim's audit did not hold (not specific to this frontier):" if gaps else "",
                *[f"- {gap}" for gap in gaps],
            ],
        ),
        section("RELATED FRONTIERS", [f"- {slug}/{n['id']} ({n['status']}): {n['proposition']}" for n in related]),
        section("WHAT WOULD CLOSE IT", [CLOSES["not_held" if not_held(node) else node["status"]]]),
        section(
            "SUBMIT",
            [
                "Proposal body to fill in. join.txt lists the other kinds.",
                skeleton(
                    "challenge",
                    {"claim": slug, "nodeId": node_id},
                    {
                        "aspect": "frontier",
                        "statement": "<what you found, with the exact manifestation and printed locator>",
                        "proposedChange": {"status": "<new status, or remove proposedChange>"},
                    },
                ),
            ],
        ),
    ]
    return "\n".join(part for part in parts if part)


def claim_brief(data, claim, sha):
    slug = claim["slug"]
    root = next(node["id"] for node in claim["nodes"] if node["type"] == "root_claim")
    ref = f"{slug}/{root}"
    counts = claim["counts"]
    shared = [item for item in data["sharedDependencies"] if claim["rootId"] in item["dependent_root_ids"]]
    parts = [
        header(ref, data, sha),
        step_zero(ref),
        section(
            "IN ONE LINE",
            [f"A claim with {counts['nodes']} nodes, {counts['edges']} edges and {counts['frontiers']} frontiers."],
        ),
        section("THE CLAIM", claim_lines(claim)),
        section("WHAT THE AUDIT SAYS SURVIVES", [claim["survival"]]),
        section("NODES", [f"- {n['id']} [{n['type']}, {n['status']}, {n['sensitivity']}]: {n['proposition']}" for n in claim["nodes"]]),
        section("EDGES (DEPENDENCY -> DEPENDENT)", [f"- {e['source']} -> {e['target']} [{e['type']}]: {e['statement']}" for e in claim["edges"]]),
        section("SENSITIVITY MECHANISMS", [f"- {node_id}: {text}" for node_id, text in mechanisms(claim).items()]),
        section("SOURCES THE AUDIT DID NOT HOLD", [f"- {gap}" for gap in claim["frontierSummary"]["acquisition_gaps"]]),
        section("SHARED DEPENDENCIES", [f"- {item['canonical_dependency_id']}: {item['correlation_mechanism']}" for item in shared]),
        section(
            "WHAT TO LOOK FOR",
            ["A dependency the graph is missing, evidence counted twice, or a statement wider", "than its locator supports."],
        ),
        section(
            "SUBMIT",
            [
                "Proposal body to fill in for a missing dependency. join.txt lists the other kinds.",
                skeleton(
                    "new_node",
                    {"claim": slug},
                    {
                        "node": {
                            "type": "<node type>",
                            "proposition": "<one atomic proposition>",
                            "status": "<status>",
                            "evidenceClasses": ["<class>"],
                            "sensitivity": "<sensitivity>",
                            "locators": [
                                {
                                    "sourceId": "<source>",
                                    "manifestation": "<exact edition or copy you opened>",
                                    "locator": "<printed page, table or figure>",
                                    "supportScope": "<what it supports, and no more>",
                                }
                            ],
                        },
                        "edges": [{"source": "$new", "target": root, "type": "<edge type>", "statement": "<why>"}],
                    },
                ),
            ],
        ),
    ]
    return "\n".join(part for part in parts if part)


def build():
    raw = (ROOT / "data/claims.json").read_bytes()
    data, sha = json.loads(raw), hashlib.sha256(raw).hexdigest()
    files, index = {}, []
    for claim in data["claims"]:
        root = next(node["id"] for node in claim["nodes"] if node["type"] == "root_claim")
        path = f"briefs/{claim['slug']}/claim.txt"
        files[path] = claim_brief(data, claim, sha)
        index.append({"ref": f"{claim['slug']}/{root}", "kind": "claim", "path": path})
        for node in claim["nodes"]:
            if node["type"] == FRONTIER:
                path = f"briefs/{claim['slug']}/{node['id']}.txt"
                files[path] = frontier_brief(data, claim, node, sha)
                index.append({"ref": f"{claim['slug']}/{node['id']}", "kind": "frontier", "path": path})
    document = {"siteUrl": SITE_URL, "claimsJsonSha256": sha, "briefs": index}
    files["briefs/index.json"] = json.dumps(document, indent=2) + "\n"
    return data, sha, files


def check_content(data, sha, files):
    """Invariants that hold for any correct output."""
    source = (ROOT / "tests/validate_public_export.py").read_text(encoding="utf-8")
    patterns = re.findall(r'^    "([a-z A-Z]+)": r"(.+)",$', source, re.M)
    assert len(patterns) == 7, "could not read the forbidden patterns"
    briefs = {path: text for path, text in files.items() if path.endswith(".txt")}
    frontiers = sum(node["type"] == FRONTIER for claim in data["claims"] for node in claim["nodes"])
    assert len(briefs) == frontiers + len(data["claims"])
    for path, text in briefs.items():
        stem = path.removeprefix("briefs/").removesuffix(".txt")
        ref = text.split("\n", 1)[0].split(": ", 1)[1]
        assert ref == stem or (stem.endswith("/claim") and ref.split("/")[0] == stem.split("/")[0]), path
        assert sha in text and f"{SITE_URL}/join.txt" in text, path
        assert not re.search(r"\bNone\b|undefined", text), path
        assert not re.search(r"=== [^\n]+ ===\n\s*(===|\Z)", text), f"empty section in {path}"
        json.loads(text[text.index("\n{\n") :])
    join = (ROOT / "join.txt").read_text(encoding="utf-8")
    assert SITE_URL in join
    for path, text in {**briefs, "join.txt": join}.items():
        for label, pattern in patterns:
            assert not re.search(pattern, text, re.I), f"{path}: {label}"


def main():
    data, sha, files = build()
    check_content(data, sha, files)
    existing = {str(p.relative_to(ROOT)) for p in BRIEFS.rglob("*") if p.is_file()} if BRIEFS.is_dir() else set()
    if "--check" in sys.argv[1:]:
        stale = sorted(existing - set(files))
        changed = sorted(p for p in files if p not in existing or (ROOT / p).read_text(encoding="utf-8") != files[p])
        if stale or changed:
            raise SystemExit(f"briefs are out of date; run tools/build_briefs.py: {stale + changed}")
        print("briefs_validation=PASS")
        return
    for path in existing - set(files):
        (ROOT / path).unlink()
    for path, text in files.items():
        (ROOT / path).parent.mkdir(parents=True, exist_ok=True)
        (ROOT / path).write_text(text, encoding="utf-8")
    print(f"wrote {len(files)} files")


if __name__ == "__main__":
    main()
