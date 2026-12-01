import { EVIDENCE, FRONTIER, SENSITIVITY, STATUS, TYPES, briefFor, briefLine, challengeUrl, issuesUrl, lookup, pathToRoot, proposalUrl, refOf, sharedFor, shorten, whyStopped } from "../data.js";
import { breadcrumbs, briefReader, copyBox, detailsList, el, heading, link, section } from "../dom.js";
import { claimHref, nodeHref } from "../router.js";
import { nodePills } from "./catalogue.js";

function edgeItem(claim, edge, otherId) {
  const other = claim.nodes.get(otherId);
  return el("li", "",
    el("p", "", link(nodeHref(claim, other), `${other.id}: ${shorten(other.proposition, 150)}`)),
    el("p", "muted", el("code", "", edge.type), ` ${edge.statement}`));
}

export function locatorBlock(locator) {
  return el("div", "locator",
    el("p", "", el("strong", "", locator.sourceId), ` (${locator.manifestation}), ${locator.locator}`),
    el("p", "muted", locator.supportScope));
}

export function renderNode(view, { index, briefs, route }) {
  const found = lookup(index, route.slug, route.nodeId);
  if (!found) return undefined;
  const { claim, node } = found;
  const ref = refOf(claim, node);
  const isFrontier = node.type === FRONTIER;
  const brief = isFrontier ? briefFor(briefs, ref) : null;
  const stopped = whyStopped(node);
  const title = shorten(node.proposition, 120);

  const path = pathToRoot(claim, node.id) ?? [];
  const onPath = new Set(path.map((edge) => edge.id));
  const others = claim.outOf.get(node.id).filter((edge) => !onPath.has(edge.id));
  const dependencies = claim.into.get(node.id);
  const mechanism = claim.mechanisms.get(node.id);

  const left = el("div", "main-column",
    title === node.proposition ? null : section("Proposition", el("p", "proposition", node.proposition)),
    stopped ? section("Why the audit stopped", el("p", stopped.auditLimit ? "audit-note" : "", stopped.text)) : null,
    mechanism ? section("Why it matters", el("p", "", mechanism)) : null,
    path.length ? section("What depends on it", el("p", "muted", "One path to the root claim."), el("ol", "steps", ...path.map((edge) => edgeItem(claim, edge, edge.target)))) : null,
    others.length ? section("Also depends on it directly", el("ul", "steps", ...others.map((edge) => edgeItem(claim, edge, edge.target)))) : null,
    dependencies.length ? section("What it depends on", el("ul", "steps", ...dependencies.map((edge) => edgeItem(claim, edge, edge.source)))) : null,
    section("Evidence and locators", ...(node.locators.length ? node.locators.map(locatorBlock) : [el("p", "", "No locator is recorded for this frontier.")])));

  const right = el("aside", "side-column",
    el("div", "panel",
      el("h2", "", isFrontier ? "Work this frontier" : "Check this node"),
      el("p", "", isFrontier
        ? "Copy the line above into your agent, or work on it yourself. Check every locator against the source before you submit anything."
        : "Open the cited source at the locator and compare it with the proposition."),
      brief ? el("p", "", link(brief.path, "Open the brief")) : null,
      brief ? briefReader(brief.path) : null,
      el("ul", "plain",
        isFrontier ? el("li", "", link(proposalUrl(ref), "Submit a checked proposal")) : null,
        el("li", "", link(challengeUrl(ref, isFrontier ? "frontier" : "node"), isFrontier ? "Challenge this frontier" : "Challenge this node")),
        el("li", "", link(claim.raw.recordUrl, "Source record")))),
    el("div", "panel", el("h2", "", "Details"), detailsList([
      ["Ref", el("code", "", ref)],
      ["Type", TYPES[node.type] ?? node.type],
      ["Status", `${STATUS[node.status].label}. ${STATUS[node.status].means}`],
      ["Sensitivity", `${SENSITIVITY[node.sensitivity].label}. ${SENSITIVITY[node.sensitivity].means}`],
      ["Evidence", node.evidenceClasses.map((code) => `${code} (${EVIDENCE[code] ?? code})`).join(", ")],
      ["Depth", String(node.depth)],
      ["Claim", link(claimHref(claim), claim.raw.shortTitle)],
      ["Dataset", el("code", "", index.data.datasetId)],
      ["claims.json sha256", el("code", "", briefs?.claimsJsonSha256 ?? "see the export manifest")],
    ])),
    el("div", "panel", el("h2", "", "Activity"),
      el("p", "", "Discussion lives in the repository's issues. Nothing has been recorded on this site yet."),
      el("p", "", link(issuesUrl(ref), "Find issues that name this ref"))));

  const shared = sharedFor(index, claim).filter((item) => item.node_refs?.some((raw) => raw === node.id || raw === `${claim.raw.rootId}::${node.id}`));
  if (shared.length) {
    left.append(section("Shared dependency", ...shared.map((item) => el("p", "", `Double-counting risk: ${item.double_counting_risk}. ${item.correlation_mechanism}`))));
  }

  view.replaceChildren(
    breadcrumbs(
      isFrontier ? ["Frontiers", "#/frontiers"] : ["Claims", "#/claims"],
      [claim.raw.shortTitle, claimHref(claim)],
      [node.id]),
    el("div", "node-title", heading(title)),
    nodePills(node),
    ...(brief ? [copyBox(briefLine(briefs, brief.path))] : []),
    el("div", "two-column", left, right),
    el("p", "report", "Wrong or mislocated? ", link(challengeUrl(ref, "wording"), "Report this statement")),
  );
  return `${node.id} · ${claim.raw.shortTitle}`;
}
