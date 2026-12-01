import { FRONTIER, REVIEW, SENSITIVITY, STATUS, TYPES, briefFor, briefLine, challengeUrl, refOf, sharedFor } from "../data.js";
import { $, breadcrumbs, briefReader, copyBox, copyButton, detailsList, el, heading, link, pill, section } from "../dom.js";
import { nodeHref } from "../router.js";
import { resultRow } from "./catalogue.js";
import { locatorBlock } from "./node.js";

const state = { claim: null, briefs: null, selected: null, search: "", type: "all", sensitivities: new Set(), frontiersOnly: false, visible: new Set() };

// --- graph explorer -------------------------------------------------------

function nodeMatches(node) {
  if (state.frontiersOnly && node.type !== FRONTIER) return false;
  if (!state.sensitivities.has(node.sensitivity)) return false;
  if (state.type !== "all" && node.type !== state.type) return false;
  const query = state.search.trim().toLowerCase();
  return !query || [node.id, node.type, node.proposition, node.status, node.sensitivity].join(" ").toLowerCase().includes(query);
}

function createNodeButton(node) {
  const button = el("button", "graph-node",
    el("span", "node-meta", el("span", "", TYPES[node.type] ?? node.type), el("span", "", node.id)),
    el("p", "", node.proposition));
  button.type = "button";
  button.dataset.id = node.id;
  button.dataset.type = node.type;
  button.dataset.sensitivity = node.sensitivity;
  button.setAttribute("aria-label", `${TYPES[node.type] ?? node.type}: ${node.proposition}`);
  button.setAttribute("aria-pressed", String(state.selected === node.id));
  button.classList.toggle("selected", state.selected === node.id);
  button.addEventListener("click", () => selectNode(node.id));
  return button;
}

function renderGraph() {
  const visible = state.claim.raw.nodes.filter(nodeMatches);
  state.visible = new Set(visible.map((node) => node.id));
  $("#visible-count").textContent = String(visible.length);
  $("#graph-empty").hidden = visible.length !== 0;
  const depths = [...new Set(state.claim.raw.nodes.map((node) => node.depth))].sort((a, b) => a - b);
  $("#graph-columns").replaceChildren(...depths.map((depth) => el("div", "depth-column",
    el("div", "depth-title", depth === 0 ? "Root" : `Depth ${depth}`),
    ...visible.filter((node) => node.depth === depth).map(createNodeButton))));
  if (state.selected && !state.visible.has(state.selected)) {
    state.selected = null;
    renderInspector();
  }
  requestAnimationFrame(drawEdges);
}

function drawEdges() {
  if (!state.claim) return;
  const stage = $("#graph-stage");
  const svg = $("#edge-layer");
  const stageRect = stage.getBoundingClientRect();
  const width = Math.max(stage.scrollWidth, stage.clientWidth);
  const height = Math.max(stage.scrollHeight, stage.clientHeight);
  svg.setAttribute("width", String(width));
  svg.setAttribute("height", String(height));
  svg.setAttribute("viewBox", `0 0 ${width} ${height}`);
  svg.replaceChildren();
  for (const edge of state.claim.raw.edges) {
    if (!state.visible.has(edge.source) || !state.visible.has(edge.target)) continue;
    const source = stage.querySelector(`[data-id="${edge.source}"]`);
    const target = stage.querySelector(`[data-id="${edge.target}"]`);
    if (!source || !target) continue;
    const a = source.getBoundingClientRect();
    const b = target.getBoundingClientRect();
    const ax = a.left - stageRect.left + stage.scrollLeft;
    const ay = a.top - stageRect.top + stage.scrollTop + a.height / 2;
    const bx = b.right - stageRect.left + stage.scrollLeft;
    const by = b.top - stageRect.top + stage.scrollTop + b.height / 2;
    const bend = Math.max(30, Math.abs(ax - bx) * 0.42);
    const path = document.createElementNS("http://www.w3.org/2000/svg", "path");
    path.setAttribute("d", `M ${ax} ${ay} C ${ax - bend} ${ay}, ${bx + bend} ${by}, ${bx} ${by}`);
    if (state.claim.nodes.get(edge.source).type === FRONTIER) path.classList.add("frontier-edge");
    if ([edge.source, edge.target].includes(state.selected)) path.classList.add("highlight");
    svg.append(path);
  }
}

function selectNode(id) {
  state.selected = id;
  document.querySelectorAll(".graph-node").forEach((button) => {
    button.classList.toggle("selected", button.dataset.id === id);
    button.setAttribute("aria-pressed", String(button.dataset.id === id));
  });
  renderInspector();
  drawEdges();
}

function renderInspector() {
  const { claim } = state;
  const node = claim.nodes.get(state.selected);
  $("#inspector-placeholder").hidden = Boolean(node);
  const content = $("#inspector-content");
  content.hidden = !node;
  content.replaceChildren();
  if (!node) return;
  const brief = node.type === FRONTIER ? briefFor(state.briefs, refOf(claim, node)) : null;
  const related = claim.raw.edges.filter((edge) => edge.source === node.id || edge.target === node.id);
  content.append(
    el("p", "eyebrow", `${node.id} · depth ${node.depth}`),
    el("h3", "", node.proposition),
    el("p", "pill-row", pill({ label: TYPES[node.type] ?? node.type }), pill(STATUS[node.status]), pill(SENSITIVITY[node.sensitivity])),
    el("p", "inspector-actions", link(nodeHref(claim, node), "Open node page", "button"),
      brief ? copyButton("Copy prompt", briefLine(state.briefs, brief.path), "button") : null),
    el("section", "inspector-section", el("h4", "", "Evidence and locators"),
      ...(node.locators.length ? node.locators.map(locatorBlock) : [el("p", "", "No locator: this node is an explicit frontier.")])),
    el("section", "inspector-section", el("h4", "", `Immediate edges · ${related.length}`),
      ...related.map((edge) => el("div", "edge-item",
        el("strong", "", `${edge.type} · ${edge.source === node.id ? `supports ${edge.target}` : `depends on ${edge.source}`}`),
        el("p", "", edge.statement),
        el("p", "muted", `Review: ${REVIEW[edge.reviewStatus]?.label ?? edge.reviewStatus}. `, link(challengeUrl(`${claim.slug}/${edge.id}`, "edge"), "Challenge this edge"))))),
  );
}

function renderFilters() {
  $("#sensitivity-filters").replaceChildren(...Object.entries(SENSITIVITY).map(([key, info]) => {
    const input = el("input");
    input.type = "checkbox";
    input.checked = state.sensitivities.has(key);
    input.addEventListener("change", () => {
      if (input.checked) state.sensitivities.add(key);
      else state.sensitivities.delete(key);
      renderGraph();
    });
    return el("label", "filter-check", input, el("i", `dot ${info.className}`), info.label);
  }));
  const types = [...new Set(state.claim.raw.nodes.map((node) => node.type))].sort((a, b) => TYPES[a].localeCompare(TYPES[b]));
  $("#type-filter").replaceChildren(new Option("All node types", "all"), ...types.map((type) => new Option(TYPES[type], type)));
  $("#type-filter").value = state.type;
}

function resetExplorer() {
  Object.assign(state, { selected: null, search: "", type: "all", frontiersOnly: false, sensitivities: new Set(Object.keys(SENSITIVITY)) });
  $("#node-search").value = "";
  $("#show-frontiers").setAttribute("aria-pressed", "false");
  renderFilters();
  renderGraph();
  renderInspector();
}

export function bindExplorer() {
  $("#node-search").addEventListener("input", (event) => {
    state.search = event.target.value;
    renderGraph();
  });
  $("#type-filter").addEventListener("change", (event) => {
    state.type = event.target.value;
    renderGraph();
  });
  $("#show-frontiers").addEventListener("click", (event) => {
    state.frontiersOnly = !state.frontiersOnly;
    event.currentTarget.setAttribute("aria-pressed", String(state.frontiersOnly));
    renderGraph();
  });
  $("#reset-filters").addEventListener("click", resetExplorer);
  $("#graph-stage").addEventListener("scroll", () => requestAnimationFrame(drawEdges));
  window.addEventListener("resize", () => requestAnimationFrame(drawEdges));
}

// --- page -----------------------------------------------------------------

export function renderClaim(view, { index, briefs, route }) {
  const claim = index.claims.get(route.slug);
  if (!claim) return undefined;
  const { raw } = claim;
  const ref = refOf(claim, claim.root);
  const brief = briefFor(briefs, ref);
  Object.assign(state, { claim, briefs });

  const frontiers = raw.nodes.filter((node) => node.type === FRONTIER);
  $("#claim-head").replaceChildren(
    breadcrumbs(["Claims", "#/claims"], [raw.shortTitle]),
    heading(raw.title),
    el("p", "pill-row", pill({ label: `${frontiers.length} frontiers`, className: "frontier" }), pill({ label: `${raw.counts.verdictCapableFrontiers} verdict-capable`, className: "verdict" }), pill({ label: String(raw.year) })),
    ...(brief ? [copyBox(briefLine(briefs, brief.path)), briefReader(brief.path)] : []),
    el("div", "two-column",
      el("div", "main-column",
        section("Root claim", el("p", "proposition", raw.rootClaim)),
        section("What survives when the weak links move", el("p", "", raw.survival))),
      el("aside", "side-column", el("div", "panel", el("h2", "", "Details"), detailsList([
        ["Citation", raw.citation],
        ["Source", link(raw.recordUrl, "Source record")],
        ["Root node", link(nodeHref(claim, claim.root), ref)],
        ["Nodes", String(raw.counts.nodes)],
        ["Edges", String(raw.counts.edges)],
        ["Frontiers", String(raw.counts.frontiers)],
      ])))),
    section("Frontiers under this claim", el("ol", "rows", ...frontiers.map((node) => resultRow({ claim, node, ref: refOf(claim, node) })))),
  );
  const mechanisms = [...claim.mechanisms].map(([id, text]) => el("li", "", link(nodeHref(claim, claim.nodes.get(id)), id), ` ${text}`));
  $("#claim-rest").replaceChildren(
    section("Sensitivity mechanisms", el("ul", "steps", ...mechanisms)),
    section("Sources the audit did not hold", el("ul", "steps", ...raw.frontierSummary.acquisition_gaps.map((gap) => el("li", "", gap)))),
    section("Shared dependencies",
      el("p", "muted", "Repeated papers, calibrations or pipelines can look like independent evidence when they are not."),
      ...sharedFor(index, claim).map((item) => el("article", "card",
        el("h3", "", item.canonical_dependency_id.replace(/^SD-/, "").replaceAll("-", " ").toLowerCase()),
        el("p", "", item.correlation_mechanism),
        el("p", "muted", `Double-counting risk: ${item.double_counting_risk}. Scope: ${item.correlation_scope}.`)))),
  );
  view.hidden = false; // the graph measures itself
  resetExplorer();
  return raw.shortTitle;
}
