"""Read-only access to the published dataset."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parents[2]
REPO_DIR = PROJECT_DIR.parent
SCHEMA_DIR = PROJECT_DIR / "schema"
FRONTIER = "unresolved_frontier"


class AtlasError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(f"{code}: {message}")
        self.code = code
        self.message = message


def load_schema(name: str) -> dict:
    return json.loads((SCHEMA_DIR / f"{name}.schema.json").read_text(encoding="utf-8"))


class Claim:
    """One claim with the indexes the tools need."""

    def __init__(self, raw: dict):
        self.raw = raw
        self.slug: str = raw["slug"]
        self.root_id: str = raw["rootId"]
        self.nodes: dict[str, dict] = {node["id"]: node for node in raw["nodes"]}
        self.edges: dict[str, dict] = {edge["id"]: edge for edge in raw["edges"]}
        self.root_node_id: str = next(n["id"] for n in raw["nodes"] if n["type"] == "root_claim")
        self.into: dict[str, list[dict]] = {node_id: [] for node_id in self.nodes}
        self.out_of: dict[str, list[dict]] = {node_id: [] for node_id in self.nodes}
        for edge in raw["edges"]:
            # Broken endpoints are reported by validate(), not raised here.
            if edge["source"] in self.nodes and edge["target"] in self.nodes:
                self.into[edge["target"]].append(edge)
                self.out_of[edge["source"]].append(edge)
        self.mechanisms: dict[str, str] = {
            item["node_id"]: item["mechanism"]
            for items in raw["sensitivitySummary"].values()
            for item in items
        }

    def ref(self, item_id: str) -> str:
        return f"{self.slug}/{item_id}"


class Store:
    """A snapshot of claims.json. Nothing in this class writes."""

    def __init__(self, data_dir: Path):
        self.data_dir = Path(data_dir).resolve()
        try:
            raw = (self.data_dir / "claims.json").read_bytes()
            self.manifest = json.loads((self.data_dir / "export-manifest.json").read_bytes())
            self.data = json.loads(raw)
        except (OSError, ValueError) as error:
            raise AtlasError("dataset_unreadable", f"cannot load the dataset: {error}") from error
        self.sha256 = hashlib.sha256(raw).hexdigest()
        self.sha_matches = self.sha256 == self.manifest.get("claimsJsonSha256")
        try:
            self.claims: dict[str, Claim] = {c["slug"]: Claim(c) for c in self.data["claims"]}
        except (KeyError, TypeError, StopIteration) as error:
            raise AtlasError("dataset_malformed", f"claims.json has an unexpected shape: {error!r}") from error
        self.by_root = {claim.root_id: claim for claim in self.claims.values()}

    @classmethod
    def from_env(cls) -> Store:
        return cls(Path(os.environ.get("ATLAS_DATA_DIR") or REPO_DIR / "data"))

    @property
    def base(self) -> dict:
        return {"datasetId": self.data["datasetId"], "claimsJsonSha256": self.sha256}

    def claim(self, key: str) -> Claim:
        """Resolve a claim slug or its rootId alias."""
        found = self.claims.get(key) or self.by_root.get(key)
        if not found:
            raise AtlasError("unknown_claim", f"no claim {key!r}; known slugs: {', '.join(sorted(self.claims))}")
        return found

    def _split(self, ref: str) -> tuple[Claim, str | None]:
        for separator in ("::", "/"):
            if separator in ref:
                claim_key, item_id = ref.split(separator, 1)
                return self.claim(claim_key), item_id
        return self.claim(ref), None

    def node(self, ref: str) -> tuple[Claim, dict]:
        """Resolve slug/nodeId, rootId::nodeId, or a bare rootId or slug (its root node)."""
        claim, node_id = self._split(ref)
        node = claim.nodes.get(node_id or claim.root_node_id)
        if not node:
            raise AtlasError("unknown_ref", f"claim {claim.slug!r} has no node {node_id!r}")
        return claim, node

    def edge(self, ref: str) -> tuple[Claim, dict]:
        claim, edge_id = self._split(ref)
        edge = claim.edges.get(edge_id or "")
        if not edge:
            raise AtlasError("unknown_ref", f"claim {claim.slug!r} has no edge {edge_id!r}")
        return claim, edge

    def shared_node_refs(self, record: dict) -> list[str]:
        """Canonical refs for a shared record; its node_refs mix bare ids and rootId::id."""
        refs = []
        for raw in record.get("node_refs", []):
            if "::" in raw:
                claim, node = self.node(raw)
                refs.append(claim.ref(node["id"]))
                continue
            owners = [claim for claim in self.claims.values() if raw in claim.nodes]
            if len(owners) != 1:
                raise AtlasError("unknown_ref", f"shared dependency node {raw!r} does not resolve to one claim")
            refs.append(owners[0].ref(raw))
        return refs

    def shared(self, claim: Claim | None = None) -> list[dict]:
        return [
            {**record, "refs": self.shared_node_refs(record)}
            for record in self.data["sharedDependencies"]
            if claim is None or claim.root_id in record["dependent_root_ids"]
        ]
