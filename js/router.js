// Hash routes. parse and format are pure; listen() wires the browser.

const STATIC = { "": "home", frontiers: "frontiers", claims: "claims", method: "method", contribute: "contribute" };

function decode(part) {
  try {
    return decodeURIComponent(part);
  } catch {
    return part;
  }
}

// Returns a route, or null for a hash that is not a route (such as "#main").
export function parse(hash) {
  if (hash === "" || hash === "#") return { view: "home", query: {} };
  if (!hash.startsWith("#/")) return null;
  const [path, search = ""] = hash.slice(2).split(/\?(.*)/s);
  const query = Object.fromEntries(new URLSearchParams(search));
  const parts = path.replace(/\/+$/, "").split("/").map(decode);
  if (parts.length === 1 && Object.hasOwn(STATIC, parts[0])) return { view: STATIC[parts[0]], query };
  if (parts[0] === "claims" && parts.every(Boolean)) {
    if (parts.length === 2) return { view: "claim", slug: parts[1], query };
    if (parts.length === 3) return { view: "node", slug: parts[1], nodeId: parts[2], query };
  }
  return { view: "notfound", query };
}

export function format({ view, slug, nodeId, query = {} }) {
  const paths = {
    home: "",
    claim: `claims/${encodeURIComponent(slug)}`,
    node: `claims/${encodeURIComponent(slug)}/${encodeURIComponent(nodeId)}`,
  };
  const search = new URLSearchParams(query).toString();
  return `#/${paths[view] ?? view}${search ? `?${search}` : ""}`;
}

export const claimHref = (claim) => format({ view: "claim", slug: claim.slug });
export const nodeHref = (claim, node) => format({ view: "node", slug: claim.slug, nodeId: node.id });

export function listen(onRoute) {
  window.addEventListener("hashchange", () => {
    const route = parse(location.hash);
    if (route) onRoute(route, true);
  });
  onRoute(parse(location.hash) ?? { view: "home", query: {} }, false);
}
