"""The proposals queue: one JSON file per proposal, never overwritten."""

from __future__ import annotations

import json
import os
import re
import secrets
from datetime import datetime, timezone
from pathlib import Path

from .store import REPO_DIR, AtlasError, Store
from .validation import BODY_FIELDS, Report, validate_proposal

ID_PATTERN = re.compile(
    r"[0-9]{8}T[0-9]{6}Z-(?:new-claim|new-node|new-edge|new-source|challenge)-[0-9a-f]{8}"
)
MAX_FILE_BYTES = 512_000


def build(store: Store, body: dict, author: dict) -> dict:
    """Complete a proposal body with the server-filled fields."""
    now = datetime.now(timezone.utc)
    kind = str(body.get("kind", "")).replace("_", "-")
    return {
        "proposalVersion": 1,
        "id": f"{now:%Y%m%dT%H%M%SZ}-{kind}-{secrets.token_hex(4)}",
        "kind": body.get("kind"),
        "status": "pending",
        "createdAt": f"{now:%Y-%m-%dT%H:%M:%SZ}",
        "author": author,
        "base": store.base,
        **{key: body[key] for key in BODY_FIELDS if key in body},
    }


class Queue:
    def __init__(self, directory: Path, data_dir: Path):
        self.dir = Path(directory).resolve()
        data_dir = Path(data_dir).resolve()
        if self.dir == data_dir or data_dir in self.dir.parents:
            raise AtlasError("bad_configuration", "the proposals directory must not be inside the data directory")

    @classmethod
    def from_env(cls, store: Store) -> Queue:
        return cls(Path(os.environ.get("ATLAS_PROPOSALS_DIR") or REPO_DIR / "proposals"), store.data_dir)

    def path(self, proposal_id: str) -> Path:
        if not ID_PATTERN.fullmatch(proposal_id):
            raise AtlasError("bad_id", "not a proposal id")
        return self.dir / f"{proposal_id}.json"

    def ids(self) -> list[str]:
        if not self.dir.is_dir():
            return []
        return sorted(p.stem for p in self.dir.glob("*.json") if ID_PATTERN.fullmatch(p.stem))

    def get(self, proposal_id: str) -> dict:
        path = self.path(proposal_id)
        if path.is_symlink() or not path.is_file():
            raise AtlasError("unknown_proposal", f"no proposal {proposal_id}")
        try:
            if path.stat().st_size > MAX_FILE_BYTES:
                raise ValueError("file is too large")
            document = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(document, dict):
                raise ValueError("not a JSON object")
        except (OSError, ValueError) as error:
            raise AtlasError("unreadable_proposal", f"{proposal_id}: {error}") from error
        return document

    def documents(self) -> list[tuple[str, dict | AtlasError]]:
        result: list[tuple[str, dict | AtlasError]] = []
        for proposal_id in self.ids():
            try:
                result.append((proposal_id, self.get(proposal_id)))
            except AtlasError as error:
                result.append((proposal_id, error))
        return result

    def find_duplicate(self, proposal: dict) -> str | None:
        """A pending proposal with the same kind, target and payload, if any."""
        keys = ("kind", "status", "target", "payload")
        for proposal_id, document in self.documents():
            if isinstance(document, dict) and all(document.get(k) == proposal.get(k) for k in keys):
                return proposal_id
        return None

    def submit(self, store: Store, body: dict, author: dict) -> dict:
        """Validate, then write exactly one new file. A failed check writes nothing."""
        proposal = build(store, body, author)
        report = validate_proposal(store, proposal)
        duplicate = self.find_duplicate(proposal) if report["ok"] else None
        if duplicate:
            extra = Report()
            extra.error("duplicate_proposal", "$", f"the queue already holds this proposal as {duplicate}")
            report = {**report, "ok": False, "errors": extra.errors}
        if not report["ok"]:
            return {"written": False, "id": None, "path": None, "validation": report}
        path = self._write_new(proposal)
        return {"written": True, "id": proposal["id"], "path": str(path), "validation": report}

    def _write_new(self, proposal: dict) -> Path:
        self.dir.mkdir(parents=True, exist_ok=True)
        path = self.path(proposal["id"])
        temporary = self.dir / f".{proposal['id']}.{secrets.token_hex(4)}.tmp"
        try:
            with open(temporary, "x", encoding="utf-8") as handle:
                json.dump(proposal, handle, ensure_ascii=False, indent=2)
                handle.write("\n")
                handle.flush()
                os.fsync(handle.fileno())
            # link() is atomic and, unlike rename(), fails if the name is taken.
            os.link(temporary, path)
        except FileExistsError as error:
            raise AtlasError("id_collision", "a proposal with this id already exists; retry") from error
        except OSError as error:
            raise AtlasError("write_failed", f"could not write the proposal: {error.strerror or error}") from error
        finally:
            temporary.unlink(missing_ok=True)
        return path
