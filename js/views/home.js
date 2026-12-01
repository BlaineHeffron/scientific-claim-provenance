import { joinLine, whereToStart, shorten } from "../data.js";
import { copyBox, el, heading, link, section } from "../dom.js";
import { claimHref, nodeHref } from "../router.js";
import { renderCatalogue } from "./catalogue.js";

export function claimCard(claim) {
  const { raw } = claim;
  return el("article", "card",
    el("p", "eyebrow", `${raw.shortTitle} · ${raw.year}`),
    el("h3", "", link(claimHref(claim), raw.title)),
    el("p", "", raw.rootClaim),
    el("p", "muted", `${raw.counts.frontiers} frontiers, ${raw.counts.verdictCapableFrontiers} of them verdict-capable · ${raw.counts.nodes} nodes`));
}

function counts(data) {
  const { claims, nodes, edges, frontiers, reverseReviewedEdges } = data.counts;
  const rows = [
    [frontiers, "Frontiers", "Places where the audit stopped. Not all are gaps in the science."],
    [nodes, "Nodes", `Single propositions under ${claims} claims, frontiers included.`],
    [edges, "Edges", "Dependencies between nodes, each with a recorded review status."],
    [reverseReviewedEdges, "Reverse-reviewed edges", `The ${reverseReviewedEdges} of ${edges} edges that do not start at a frontier.`],
  ];
  const list = el("dl", "counts");
  for (const [value, label, means] of rows) {
    list.append(el("div", "", el("dt", "", label), el("dd", "", el("strong", "", String(value)), el("span", "", means))));
  }
  return list;
}

export function renderHome(view, { index, briefs, route, setQuery }) {
  const { data } = index;
  const hero = el("div", "hero",
    el("p", "eyebrow", "An evidence map, not a verdict engine"),
    heading(`${data.counts.frontiers} places where the audit stopped, under ${data.counts.claims} physics claims`),
    el("p", "lede", "The Atlas lists what each claim rests on, and every point where this audit could go no further. Pick one and work on it yourself or with your agent. A contribution counts only after a person has checked its locators against the cited source."),
    briefs ? copyBox(joinLine(briefs)) : null,
    el("p", "hint", "Paste that line into your agent, or open a frontier below and copy its own line."));
  const starts = el("div", "start-lists", ...whereToStart(index).map((list) => {
    const items = el("ul");
    for (const { claim, node, ref } of list.rows) {
      items.append(el("li", "", link(nodeHref(claim, node), shorten(node.proposition, 90)), el("code", "", ref)));
    }
    return el("div", "", el("h3", "", list.title), el("p", "muted", list.note), items);
  }));
  const body = el("div", "catalogue");
  view.replaceChildren(
    hero,
    counts(data),
    el("p", "notice", "These numbers describe one AI-assisted, bounded audit. Human validation is pending. They are not expert consensus, peer review, or a credibility score. ", link("#/method", "What the statuses mean")),
    section("Where to start", starts),
    section("The claims", el("div", "cards", ...[...index.claims.values()].map(claimCard))),
    section(`Search all ${data.counts.frontiers} frontiers`, body),
  );
  renderCatalogue(body, index, route.query, setQuery);
  return null;
}

export function renderClaims(view, { index }) {
  view.replaceChildren(
    heading("Claims"),
    el("p", "lede", "Each claim has a graph of what it depends on, and the frontiers under it."),
    el("div", "cards", ...[...index.claims.values()].map(claimCard)),
  );
  return "Claims";
}
