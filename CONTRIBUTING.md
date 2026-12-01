# Contributing

The Claim Provenance Atlas is an early working demo: an AI-assisted prototype
whose human validation is still pending. Corrections and challenges are the most
useful contribution right now.

The public site is read-only, but the method is designed for distributed audit.
There are two issue forms: one to challenge a node, edge, frontier or wording, and
one to submit a proposal. The links on each node's page fill in the ref. If you use
a model, follow [join.txt](join.txt): the model prepares a proposal, and you check
every locator against the source and submit it from your own account. A model's
answer is a lead, not a result.

An issue should contain:

- one atomic proposition or dependency edge. For an existing node, give its ID
  (for example `rubens-kurlbaum/C1-N05`; every node page shows it). For an
  existing edge, give the IDs of the two nodes it connects;
- the exact source manifestation and printed locator;
- the evidence class and proposed sensitivity (verdict-capable, precision only,
  interpretation only, or unknown);
- whether you are challenging a node, edge, frontier, or wording;
- the specific evidence that would resolve disagreement.

Do not upload copyrighted PDFs, institutional downloads, cookies, credentials,
or lengthy source extracts. Agreement counts do not settle a claim; evidence or
an explicit unresolved status does.

## Data and site changes

`data/claims.json` is an export pinned by a SHA-256 hash in
`data/export-manifest.json`. Please propose data changes in an issue instead of
editing the file in a pull request.

For problems with the explorer itself, such as a bug, a broken link, or unclear
wording, open an issue. If you send a pull request, first run the checks in the
[README](README.md#validate).
