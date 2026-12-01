import { FRONTIER, PROPOSAL_STATUS, REVIEW, SENSITIVITY, STATUS, indexData, joinLine, lookup } from "./js/data.js";
import { $, copyBox, el, pill } from "./js/dom.js";
import { format, listen } from "./js/router.js";
import { renderFrontiers } from "./js/views/catalogue.js";
import { bindExplorer, renderClaim } from "./js/views/claim.js";
import { renderClaims, renderHome } from "./js/views/home.js";
import { renderNode } from "./js/views/node.js";

const SITE = "Claim Provenance Atlas";
const NAV = { home: "home", frontiers: "frontiers", claims: "claims", claim: "claims", node: "claims", method: "method", contribute: "contribute" };
// A renderer returns the page title, null for the site title, or undefined if the target does not exist.
const RENDER = {
  home: renderHome,
  frontiers: renderFrontiers,
  claims: renderClaims,
  claim: renderClaim,
  node: renderNode,
  method: () => "Method",
  contribute: () => "Contribute",
  notfound: () => "Not found",
};

const viewOf = (name) => $(`[data-view="${name}"]`);

function show(context, route, navigated) {
  const setQuery = (query) => history.replaceState(null, "", format({ view: route.view, query }));
  let name = route.view;
  let title = RENDER[name](viewOf(name), { ...context, route, setQuery });
  if (title === undefined) {
    name = "notfound";
    title = RENDER.notfound();
  }
  for (const section of document.querySelectorAll("[data-view]")) section.hidden = section.dataset.view !== name;
  const node = name === "node" ? lookup(context.index, route.slug, route.nodeId).node : null;
  const nav = node?.type === FRONTIER ? "frontiers" : NAV[name];
  document.title = title ? `${title} · ${SITE}` : SITE;
  for (const item of document.querySelectorAll("[data-nav]")) {
    if (item.dataset.nav === nav) item.setAttribute("aria-current", "page");
    else item.removeAttribute("aria-current");
  }
  if (navigated) {
    window.scrollTo(0, 0);
    viewOf(name).querySelector("h1")?.focus({ preventScroll: true });
  }
}

function renderTaxonomy() {
  for (const [id, record] of Object.entries({ "node-status": STATUS, "sensitivity-status": SENSITIVITY, "review-status": REVIEW, "proposal-status": PROPOSAL_STATUS })) {
    $(`#${id}`).replaceChildren(...Object.values(record).map((info) => el("div", "", el("dt", "", pill(info)), el("dd", "", info.means))));
  }
}

async function loadBriefs() {
  try {
    const response = await fetch("briefs/index.json");
    return response.ok ? await response.json() : null;
  } catch {
    return null; // the site still works; copy boxes are left out
  }
}

async function init() {
  $(".skip-link").addEventListener("click", (event) => {
    event.preventDefault(); // "#main" is not a route
    $("#main").focus();
  });
  renderTaxonomy();
  try {
    const [response, briefs] = await Promise.all([fetch("data/claims.json"), loadBriefs()]);
    if (!response.ok) throw new Error(`Dataset request failed: ${response.status}`);
    const context = { index: indexData(await response.json()), briefs };
    if (briefs) $("#contribute-copy").replaceChildren(copyBox(joinLine(briefs)));
    bindExplorer();
    listen((route, navigated) => show(context, route, navigated));
  } catch (error) {
    console.error(error);
    viewOf("home").replaceChildren(
      el("h1", "", "The derived dataset could not be loaded."),
      el("p", "lede", "Run this site through a local HTTP server rather than opening index.html directly."),
    );
  }
}

init();
