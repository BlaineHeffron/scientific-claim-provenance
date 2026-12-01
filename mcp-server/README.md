# claim-atlas-mcp

A local MCP server that lets an agent read the Claim Provenance Atlas dataset and
queue proposed changes to it. It runs over stdio from a checkout of this
repository. It has no HTTP mode and makes no network requests.

## What a proposal means

The published dataset is read-only here. A write tool validates its input and
creates one new file in a local queue, with status `pending`. `accepted` means
schema-valid **and** checked by a person against the source; `disputed`,
`flagged` and `withdrawn` are also set by a person. The server only ever writes
`pending`. Passing validation says a proposal is well formed, not that it is
true. Nothing here submits a proposal anywhere or merges it into `data/`.

## Run it

You need [uv](https://docs.astral.sh/uv/) and Python 3.11 or later.

```bash
uv run --project mcp-server claim-atlas-mcp
```

Client configuration (use the absolute path of your checkout):

```json
{
  "mcpServers": {
    "claim-atlas": {
      "command": "uv",
      "args": ["run", "--project", "<checkout>/mcp-server", "claim-atlas-mcp"]
    }
  }
}
```

| Variable | Default | Meaning |
| --- | --- | --- |
| `ATLAS_DATA_DIR` | `<checkout>/data` | Directory with `claims.json` and `export-manifest.json` |
| `ATLAS_PROPOSALS_DIR` | `<checkout>/proposals` | The queue; gitignored, created on first write, must not be inside the data directory |

## References

Everything is named `<claim-slug>/<node-or-edge-id>`, for example
`rubens-kurlbaum/C1-F01`. `rootId`, `rootId::nodeId` and a bare slug (its root
node) are accepted as input. Edges point from a dependency (`source`) to the
claim that depends on it (`target`).

## Tools

| Read tool | Returns |
| --- | --- |
| `list_claims` | Claims with citation, source record, counts, and whether the data matches its hash |
| `search_claims` | Matching nodes and edges; filters, three sort orders, pagination |
| `get_claim` | One claim; nodes and edges only with `detail="full"` |
| `get_node` | One node, its locators, edges, mechanism and path to the root |
| `get_provenance_chain` | Everything upstream or downstream of a node, breadth first |
| `list_frontiers` | The places the audit stopped |
| `get_shared_dependencies` | Dependencies that can make evidence look more independent than it is |
| `list_proposals`, `get_proposal` | The local queue |
| `validate` | Errors and warnings for the dataset, one proposal (inline dry run or queued), or the queue |

| Write tool | Proposal kind |
| --- | --- |
| `propose_claim` | `new_claim` |
| `propose_node` | `new_node`, attached by at least one edge |
| `add_edge` | `new_edge` |
| `add_source` | `new_source`, a locator on an existing node |
| `propose_challenge` | `challenge` to a node, edge, frontier or wording |

A write tool returns `{written, id, path, validation}`. If validation fails,
`written` is false, nothing is created, and `validation.errors` says what to fix.
A pending proposal with the same kind, target and payload is rejected as a
duplicate, so a retry does not fill the queue.

Resources: `atlas://schema/claims`, `atlas://schema/proposal`, `atlas://method`.

## Validation

`schema/*.json` define the structure. The code adds what JSON Schema cannot say:
references resolve, ids do not collide, non-frontier nodes have a locator, no
self-loops or duplicate edges, the data matches its hash, and text passes the same
forbidden-content patterns as `tests/validate_public_export.py`. Field lengths are
capped, so long source extracts are rejected. Circular support, parallel edges and
a proposal written against an older dataset are warnings.

## Test

From the repository root:

```bash
uv run --project mcp-server pytest
```
