// Small DOM helpers. Text always goes in as text, never as markup.

export const $ = (selector) => document.querySelector(selector);

export function el(tag, className, ...children) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  node.append(...children.filter((child) => child !== null && child !== undefined));
  return node;
}

export function link(href, text, className) {
  const node = el("a", className, text);
  node.href = href;
  if (/^https?:/.test(href)) node.rel = "noreferrer";
  return node;
}

export function pill(info, extra = "") {
  const node = el("span", `pill ${info.className ?? ""} ${extra}`.trim(), info.label);
  if (info.means) node.title = info.means;
  return node;
}

export async function copyText(text) {
  try {
    await navigator.clipboard.writeText(text);
    return true;
  } catch {
    const area = el("textarea", "visually-hidden");
    area.value = text;
    document.body.append(area);
    area.select();
    const copied = document.execCommand("copy");
    area.remove();
    return copied;
  }
}

// text may be a string or a function returning a promise of one.
export function copyButton(label, text, className = "button primary") {
  const wrap = el("span", "copy-action");
  const button = el("button", className, label);
  button.type = "button";
  const status = el("span", "copy-status");
  status.setAttribute("role", "status");
  button.addEventListener("click", async () => {
    let copied = false;
    try {
      copied = await copyText(typeof text === "function" ? await text() : text);
    } catch {
      copied = false;
    }
    status.textContent = copied ? "Copied" : "Could not copy. Select the text instead.";
    setTimeout(() => { status.textContent = ""; }, 3000);
  });
  wrap.append(button, status);
  return wrap;
}

export function copyBox(line, label = "Copy for your agent") {
  return el("div", "copy-box", el("code", "", line), copyButton(label, line));
}

// A brief people can read or copy in full, for a model that cannot fetch URLs.
export function briefReader(path) {
  let text = null;
  const load = async () => {
    if (text === null) {
      const response = await fetch(path);
      if (!response.ok) throw new Error(`Brief request failed: ${response.status}`);
      text = await response.text();
    }
    return text;
  };
  const body = el("pre", "brief-text", "Loading…");
  body.tabIndex = 0;
  const details = el("details", "brief-reader", el("summary", "", "Show the brief"), body);
  details.addEventListener("toggle", async () => {
    if (!details.open) return;
    try {
      body.textContent = await load();
    } catch {
      body.textContent = "The brief could not be loaded.";
    }
  });
  return el("div", "brief-tools", copyButton("Copy the full brief", load, "button"), details);
}

export function breadcrumbs(...items) {
  const list = el("ol");
  items.forEach(([text, href], i) => {
    const item = el("li", "", href ? link(href, text) : text);
    if (i === items.length - 1) item.setAttribute("aria-current", "page");
    list.append(item);
  });
  const nav = el("nav", "breadcrumbs", list);
  nav.setAttribute("aria-label", "Breadcrumbs");
  return nav;
}

export function heading(text) {
  const h1 = el("h1", "", text);
  h1.tabIndex = -1;
  return h1;
}

export function section(title, ...children) {
  return el("section", "block", el("h2", "", title), ...children);
}

export function detailsList(rows) {
  const list = el("dl", "details-list");
  for (const [term, value] of rows) list.append(el("div", "", el("dt", "", term), el("dd", "", value)));
  return list;
}
