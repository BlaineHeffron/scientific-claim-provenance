import { EVIDENCE, FRONTIER, SORTS, STATUS, SENSITIVITY, TABS, TYPES, catalogueRows, cleanQuery, filterRows, shorten, whyStopped } from "../data.js";
import { el, heading, link, pill } from "../dom.js";
import { nodeHref } from "../router.js";

export function nodePills(node) {
  const row = el("span", "pill-row");
  if (node.type === FRONTIER) row.append(pill({ label: "Frontier", className: "frontier" }));
  else row.append(pill({ label: TYPES[node.type] ?? node.type }));
  row.append(pill(STATUS[node.status]), pill(SENSITIVITY[node.sensitivity]));
  const stopped = whyStopped(node);
  if (stopped?.auditLimit) row.append(pill({ label: stopped.short, means: stopped.text, className: "audit-limit" }));
  return row;
}

export function resultRow({ claim, node, ref }) {
  const title = link(nodeHref(claim, node), shorten(node.proposition, 190), "row-title");
  const meta = el("p", "row-meta", el("code", "", ref), ` · ${claim.raw.shortTitle} · ${node.evidenceClasses.join(", ")} · depth ${node.depth}`);
  return el("li", "row", nodePills(node), title, meta);
}

function select(label, options, value, onChange) {
  const control = el("select");
  for (const [key, text] of options) control.append(new Option(text, key, false, key === value));
  control.addEventListener("change", () => onChange(control.value));
  return el("label", "control", el("span", "", label), control);
}

// Filter state lives in the hash query; onQuery stores it without a navigation.
export function renderCatalogue(container, index, startQuery, onQuery) {
  const rows = catalogueRows(index);
  let query = cleanQuery(index, startQuery);
  const tabs = el("div", "tabs");
  tabs.setAttribute("role", "group");
  tabs.setAttribute("aria-label", "Kind");
  const controls = el("div", "controls");
  const count = el("p", "result-count");
  count.setAttribute("role", "status");
  const list = el("ol", "rows");

  const set = (key, value) => {
    query = cleanQuery(index, { ...query, [key]: value });
    onQuery(query);
    render();
  };

  function render() {
    const active = query.tab ?? "frontiers";
    tabs.replaceChildren(...Object.entries(TABS).map(([key, tab]) => {
      const button = el("button", "tab", `${tab.label} `, el("span", "", String(rows.filter((r) => tab.test(r.node)).length)));
      button.type = "button";
      button.setAttribute("aria-pressed", String(key === active));
      button.addEventListener("click", () => {
        set("tab", key);
        tabs.querySelector("[aria-pressed=true]").focus();
      });
      return button;
    }));
    const inTab = rows.filter((r) => TABS[active].test(r.node));
    const counted = (entries, test) => entries
      .map(([key, label]) => [key, label, inTab.filter((r) => test(r, key)).length])
      .filter(([key, , n]) => n || Object.values(query).includes(key))
      .map(([key, label, n]) => [key, `${label} (${n})`]);
    const labels = (record) => Object.entries(record).map(([key, info]) => [key, info.label]);
    const focused = [...controls.querySelectorAll("select")].indexOf(document.activeElement);
    controls.replaceChildren(
      select("Claim", [["", "All claims"], ...counted([...index.claims.values()].map((c) => [c.slug, c.raw.shortTitle]), (r, k) => r.claim.slug === k)], query.claim ?? "", (v) => set("claim", v)),
      select("Status", [["", "All statuses"], ...counted(labels(STATUS), (r, k) => r.node.status === k)], query.status ?? "", (v) => set("status", v)),
      select("Evidence", [["", "All evidence"], ...counted(Object.entries(EVIDENCE), (r, k) => r.node.evidenceClasses.includes(k))], query.ev ?? "", (v) => set("ev", v)),
      select("Sort", Object.entries(SORTS), query.sort ?? "depth", (v) => set("sort", v)),
    );
    controls.querySelectorAll("select")[focused]?.focus();
    const found = filterRows(rows, query);
    count.textContent = `${found.length} of ${inTab.length} shown`;
    list.replaceChildren(...found.map(resultRow));
    if (!found.length) list.append(el("li", "empty", "Nothing matches these filters."));
  }

  const search = el("input");
  search.type = "search";
  search.value = query.q ?? "";
  search.placeholder = "e.g. calibration";
  search.autocomplete = "off";
  search.addEventListener("input", () => set("q", search.value));
  const reset = el("button", "text-button", "Reset");
  reset.type = "button";
  reset.addEventListener("click", () => {
    query = {};
    search.value = "";
    onQuery(query);
    render();
  });

  const frontiers = rows.filter((r) => r.node.type === FRONTIER);
  const tally = Object.entries(SENSITIVITY)
    .map(([key, info]) => [frontiers.filter((r) => r.node.sensitivity === key).length, info.label.toLowerCase()])
    .filter(([n]) => n).map(([n, label]) => `${n} ${label}`).join(", ");
  container.replaceChildren(
    el("p", "muted", `${frontiers.length} frontiers: ${tally}.`),
    el("label", "control search", el("span", "", "Search"), search),
    tabs,
    controls,
    el("div", "result-head", count, reset),
    list,
  );
  render();
}

export function renderFrontiers(view, { index, route, setQuery }) {
  const frontiers = index.data.counts.frontiers;
  const body = el("div", "catalogue");
  view.replaceChildren(
    heading(`Search all ${frontiers} frontiers`),
    el("p", "lede", "A frontier is a place where the audit stopped. Some are limits of this audit, such as a reference it did not hold; those are marked."),
    body,
  );
  renderCatalogue(body, index, route.query, setQuery);
  return "Frontiers";
}
