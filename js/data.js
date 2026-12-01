// Pure data access: indexes, labels, catalogue filters. No DOM.

export const REPO_URL = "https://github.com/BlaineHeffron/scientific-claim-provenance";
export const FRONTIER = "unresolved_frontier";

// label: shown on pills. means: the one-line definition on the Method page.
export const SENSITIVITY = {
  verdict_capable: { label: "Verdict-capable", className: "verdict", means: "If this failed, the conclusion about the claim could change." },
  precision_only: { label: "Precision only", className: "precision", means: "If this failed, a number or its uncertainty could change, but not the conclusion." },
  interpretation_only: { label: "Interpretation only", className: "interpretation", means: "If this failed, what the result is taken to mean could change, but not the result." },
  unknown: { label: "Sensitivity unknown", className: "unknown", means: "The audit did not establish what would change." },
};

export const STATUS = {
  verified_primary: { label: "Primary source", means: "Checked in the audit against the cited primary source." },
  verified_record: { label: "Verified record", means: "Checked in the audit against a publication or bibliographic record." },
  reproduced: { label: "Reproduced", means: "Recomputed in the audit from printed values." },
  source_asserted: { label: "Source asserted", means: "Stated by the source; the audit did not check it independently." },
  unresolved: { label: "Unresolved", means: "The audit could not settle this from the sources it held." },
  inaccessible: { label: "Inaccessible", means: "The audit did not have the material. It may be unpublished, or a reference the audit did not hold." },
  depth_limited: { label: "Depth limited", means: "A step the audit did not take, because of its scope." },
};

export const REVIEW = {
  passed: { label: "Passed", means: "The audit recorded the dependency as passing its review." },
  narrowed: { label: "Narrowed", means: "The dependency was kept with a narrower statement. No edge has this status in the current data." },
};

export const PROPOSAL_STATUS = {
  pending: { label: "Pending", means: "Submitted and not yet checked by a person against the source." },
  accepted: { label: "Accepted", means: "Schema-valid, and checked by a person against the cited source. Never verified by machine." },
  disputed: { label: "Disputed", means: "Checked, and the disagreement is recorded rather than settled." },
  flagged: { label: "Flagged", means: "Mis-stated, or a locator that cannot be verified." },
  withdrawn: { label: "Withdrawn", means: "Taken back by its contributor." },
};

export const EVIDENCE = { OBS: "Observation", CAL: "Calibration", STAT: "Statistics", FORM: "Formal model", INT: "Interpretation", REC: "Record" };

export const TYPES = {
  root_claim: "Root claim",
  observation: "Observation",
  quantity_definition: "Quantity definition",
  instrument_response: "Instrument response",
  calibration: "Calibration",
  reference_standard: "Reference standard",
  sample_or_source_characterization: "Source / sample",
  entity_identification: "Entity identification",
  data_reduction: "Data reduction",
  statistical_inference: "Statistical inference",
  theoretical_model: "Theoretical model",
  auxiliary_assumption: "Auxiliary assumption",
  interpretation: "Interpretation",
  publication_record: "Publication record",
  artifact: "Artifact",
  unresolved_frontier: "Frontier",
};

export function indexData(data) {
  const claims = new Map();
  for (const raw of data.claims) {
    const nodes = new Map(raw.nodes.map((node) => [node.id, node]));
    const into = new Map(raw.nodes.map((node) => [node.id, []]));
    const outOf = new Map(raw.nodes.map((node) => [node.id, []]));
    for (const edge of raw.edges) {
      into.get(edge.target).push(edge);
      outOf.get(edge.source).push(edge);
    }
    const mechanisms = new Map(
      Object.values(raw.sensitivitySummary).flat().map((item) => [item.node_id, item.mechanism]),
    );
    const root = raw.nodes.find((node) => node.type === "root_claim");
    claims.set(raw.slug, { raw, slug: raw.slug, root, nodes, into, outOf, mechanisms });
  }
  return { data, claims };
}

export const refOf = (claim, node) => `${claim.slug}/${node.id}`;

export function lookup(index, slug, nodeId) {
  const claim = index.claims.get(slug);
  const node = claim?.nodes.get(nodeId);
  return node ? { claim, node } : null;
}

// Depth is not a strict layering, so follow edges and keep a visited set.
export function pathToRoot(claim, start) {
  const cameBy = new Map([[start, null]]);
  const queue = [start];
  while (queue.length) {
    const id = queue.shift();
    if (id === claim.root.id) {
      const path = [];
      for (let edge = cameBy.get(id); edge; edge = cameBy.get(edge.source)) path.unshift(edge);
      return path;
    }
    for (const edge of claim.outOf.get(id) ?? []) {
      if (cameBy.has(edge.target)) continue;
      cameBy.set(edge.target, edge);
      queue.push(edge.target);
    }
  }
  return null;
}

// Keep limits of this audit apart from gaps in the published record.
export function whyStopped(node) {
  if (node.type !== FRONTIER) return null;
  if (node.status === "depth_limited") return { auditLimit: true, short: "Step not taken", text: "A step this audit did not take. This is a limit of the audit, not a gap in the science." };
  if (node.status === "inaccessible" && node.proposition.includes("is not held")) {
    return { auditLimit: true, short: "Reference not held", text: "The audit did not hold this reference. This is a limit of the audit, not a gap in the science." };
  }
  if (node.status === "inaccessible") return { auditLimit: false, short: "Not obtained", text: "The audit could not obtain this material." };
  return { auditLimit: false, short: "Not settled", text: "The audit could not settle this from the sources it held." };
}

export function sharedFor(index, claim) {
  return index.data.sharedDependencies.filter((item) => item.dependent_root_ids.includes(claim.raw.rootId));
}

export function catalogueRows(index) {
  return [...index.claims.values()].flatMap((claim) => claim.raw.nodes.map((node) => ({ claim, node, ref: refOf(claim, node) })));
}

export const TABS = {
  frontiers: { label: "All frontiers", test: (n) => n.type === FRONTIER },
  verdict: { label: "Verdict-capable", test: (n) => n.type === FRONTIER && n.sensitivity === "verdict_capable" },
  precision: { label: "Precision only", test: (n) => n.type === FRONTIER && n.sensitivity === "precision_only" },
  other: { label: "Interpretation only or unknown", test: (n) => n.type === FRONTIER && ["interpretation_only", "unknown"].includes(n.sensitivity) },
  nodes: { label: "All nodes", test: () => true },
};

export const SORTS = { depth: "Closest to the root", sensitivity: "Sensitivity", claim: "Claim" };
const SENSITIVITY_ORDER = Object.keys(SENSITIVITY);

// Keep only known keys and values, so a hand-edited link cannot break the page.
export function cleanQuery(index, query) {
  const allowed = {
    tab: Object.keys(TABS),
    claim: [...index.claims.keys()],
    status: Object.keys(STATUS),
    ev: Object.keys(EVIDENCE),
    sort: Object.keys(SORTS),
  };
  const clean = {};
  for (const [key, values] of Object.entries(allowed)) if (values.includes(query[key])) clean[key] = query[key];
  if (query.q?.trim()) clean.q = query.q;
  if (clean.tab === "frontiers") delete clean.tab;
  if (clean.sort === "depth") delete clean.sort;
  return clean;
}

export function filterRows(rows, query) {
  const test = TABS[query.tab ?? "frontiers"].test;
  const needle = (query.q ?? "").trim().toLowerCase();
  const found = rows.filter(({ claim, node, ref }) =>
    test(node)
    && (!query.claim || claim.slug === query.claim)
    && (!query.status || node.status === query.status)
    && (!query.ev || node.evidenceClasses.includes(query.ev))
    && (!needle || [ref, node.proposition, TYPES[node.type], STATUS[node.status].label].join("\n").toLowerCase().includes(needle)));
  const sort = query.sort ?? "depth";
  const key = {
    depth: (row) => row.node.depth,
    sensitivity: (row) => SENSITIVITY_ORDER.indexOf(row.node.sensitivity),
    claim: () => 0, // dataset order already groups by claim
  }[sort];
  return found.sort((a, b) => key(a) - key(b)); // stable
}

export function whereToStart(index, size = 5) {
  const frontiers = filterRows(catalogueRows(index), {});
  return [
    { title: "Closest to a root claim", note: "Verdict-capable frontiers, nearest the root first.", rows: frontiers.filter((r) => r.node.sensitivity === "verdict_capable").slice(0, size) },
    { title: "A reference to find", note: "The audit did not hold a reference it needed.", rows: frontiers.filter((r) => whyStopped(r.node).short === "Reference not held").slice(0, size) },
    { title: "A step to take", note: "The audit stopped because of its scope.", rows: frontiers.filter((r) => r.node.status === "depth_limited").slice(0, size) },
  ].filter((list) => list.rows.length);
}

export function shorten(text, size) {
  if (text.length <= size * 1.2) return text; // do not cut a word or two
  const cut = text.slice(0, size);
  return `${cut.slice(0, cut.lastIndexOf(" "))}…`;
}

export const briefUrl = (briefs, path) => `${briefs.siteUrl}/${path}`;
export const joinLine = (briefs) => `Read ${briefs.siteUrl}/join.txt and follow it.`;
export const briefLine = (briefs, path) => `Read ${briefUrl(briefs, path)} and work on it, following ${briefs.siteUrl}/join.txt.`;
export const briefFor = (briefs, ref) => briefs?.briefs.find((item) => item.ref === ref) ?? null;
export const issuesUrl = (ref) => `${REPO_URL}/issues?q=${encodeURIComponent(`"${ref}"`)}`;

export function challengeUrl(ref, aspect) {
  const params = new URLSearchParams({ template: "challenge.yml", title: `[challenge] ${ref}`, atlas_ref: ref });
  if (aspect) params.set("aspect", aspect);
  return `${REPO_URL}/issues/new?${params}`;
}

export function proposalUrl(ref) {
  return `${REPO_URL}/issues/new?${new URLSearchParams({ template: "proposal.yml", title: `[proposal] ${ref}`, atlas_ref: ref })}`;
}
