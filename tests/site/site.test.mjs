import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import * as data from "../../js/data.js";
import { format, parse } from "../../js/router.js";

const read = (path) => JSON.parse(readFileSync(new URL(`../../${path}`, import.meta.url)));
const index = data.indexData(read("data/claims.json"));
const briefs = read("briefs/index.json");
const rows = data.catalogueRows(index);

test("routes round trip", () => {
  for (const route of [
    { view: "home", query: {} },
    { view: "frontiers", query: { tab: "verdict", q: "a b&c=d?e/é" } },
    { view: "claims", query: {} },
    { view: "claim", slug: "rubens-kurlbaum", query: {} },
    { view: "node", slug: "rubens-kurlbaum", nodeId: "C1-F01", query: {} },
    { view: "node", slug: "a/b", nodeId: "c?d%", query: { x: "1" } },
    { view: "method", query: {} },
    { view: "contribute", query: {} },
  ]) assert.deepEqual(parse(format(route)), route);
});

test("bad and foreign hashes", () => {
  assert.equal(parse("#main"), null);
  assert.equal(parse("#explorer"), null);
  assert.equal(parse("").view, "home");
  assert.equal(parse("#/frontiers/").view, "frontiers");
  for (const hash of ["#/nope", "#/claims/a/b/c", "#/claims//x", "#/__proto__", "#/constructor", "#//"]) {
    assert.ok(["notfound", "home"].includes(parse(hash).view), hash);
  }
  assert.equal(parse("#/nope").view, "notfound");
  assert.equal(parse("#/constructor").view, "notfound");
  assert.equal(parse("#/claims/%E0%A4%A").view, "claim");
});

test("every ref resolves and every node reaches its root", () => {
  assert.equal(rows.length, 105);
  for (const { claim, node, ref } of rows) {
    const [slug, id] = ref.split("/");
    assert.equal(data.lookup(index, slug, id).node, node);
    const path = data.pathToRoot(claim, node.id);
    let at = node.id;
    for (const edge of path) {
      assert.equal(edge.source, at);
      at = edge.target;
    }
    assert.equal(at, claim.root.id);
  }
  assert.equal(data.lookup(index, "rubens-kurlbaum", "C9-N1"), null);
  assert.equal(data.lookup(index, "nope", "C1-F01"), null);
});

test("path to root terminates on a cycle and reports no path", () => {
  const edges = [["A", "B"], ["B", "A"], ["B", "R"]].map(([source, target]) => ({ source, target }));
  const raw = {
    slug: "s",
    nodes: ["R", "A", "B", "C"].map((id) => ({ id, type: id === "R" ? "root_claim" : "observation" })),
    edges,
    sensitivitySummary: {},
  };
  const claim = data.indexData({ claims: [raw] }).claims.get("s");
  assert.deepEqual(data.pathToRoot(claim, "A"), [edges[0], edges[2]]);
  assert.equal(data.pathToRoot(claim, "C"), null);
});

test("catalogue tabs, filters and sorts", () => {
  const count = (query) => data.filterRows(rows, query).length;
  assert.equal(count({}), 24);
  assert.equal(count({ tab: "verdict" }), 15);
  assert.equal(count({ tab: "verdict" }) + count({ tab: "precision" }) + count({ tab: "other" }), 24);
  assert.equal(count({ tab: "nodes" }), 105);
  assert.equal(count({ claim: "donadi-collapse" }), 8);
  assert.equal(count({ status: "depth_limited" }), 2);
  assert.equal(count({ q: "  FRY  " }), 1);
  assert.equal(count({ q: "rubens-kurlbaum/c1-f01" }), 1);
  assert.equal(count({ q: "no such words" }), 0);
  const depths = data.filterRows(rows, { tab: "nodes" }).map((r) => r.node.depth);
  assert.deepEqual(depths, [...depths].sort());
  const order = Object.keys(data.SENSITIVITY);
  const sens = data.filterRows(rows, { sort: "sensitivity" }).map((r) => order.indexOf(r.node.sensitivity));
  assert.deepEqual(sens, [...sens].sort());
});

test("unknown query values are dropped", () => {
  assert.deepEqual(data.cleanQuery(index, { tab: "constructor", claim: "nope", status: "x", sort: "y", ev: "z", q: " ", other: "1" }), {});
  assert.deepEqual(data.cleanQuery(index, { tab: "verdict", claim: "rubens-kurlbaum", ev: "CAL", q: "x" }), { tab: "verdict", claim: "rubens-kurlbaum", ev: "CAL", q: "x" });
});

test("every value in the data has a label", () => {
  for (const { node, claim } of rows) {
    assert.ok(data.TYPES[node.type] && data.STATUS[node.status] && data.SENSITIVITY[node.sensitivity]);
    for (const code of node.evidenceClasses) assert.ok(data.EVIDENCE[code]);
    for (const edge of claim.outOf.get(node.id)) assert.ok(data.REVIEW[edge.reviewStatus]);
  }
});

test("limits of the audit are told apart from other frontiers", () => {
  const ids = (short) => rows.filter((r) => data.whyStopped(r.node)?.short === short).map((r) => r.node.id);
  assert.deepEqual(ids("Reference not held"), ["C1-F06", "C1-F08", "C2-F04", "C2-F05", "C2-F06", "C3-F05"]);
  assert.deepEqual(ids("Step not taken"), ["C2-F08", "C3-F07"]);
  // The brief generator has its own copy of this rule; the committed briefs must agree.
  const carry = { "Reference not held": [], "Step not taken": [] };
  for (const { node, ref } of rows.filter((r) => r.node.type === data.FRONTIER)) {
    const brief = readFileSync(new URL(`../../${data.briefFor(briefs, ref).path}`, import.meta.url), "utf8");
    assert.ok(brief.includes(`Why the audit stopped: ${data.whyStopped(node).text}`), ref);
    if (brief.includes("The audit did not hold this reference.")) carry["Reference not held"].push(node.id);
    if (brief.includes("A step this audit did not take.")) carry["Step not taken"].push(node.id);
  }
  for (const [short, found] of Object.entries(carry)) assert.deepEqual(found, ids(short));
});

test("briefs cover the frontiers and the roots, and links carry the ref", () => {
  for (const { node, ref } of rows) {
    const wanted = node.type === data.FRONTIER || node.type === "root_claim";
    assert.equal(Boolean(data.briefFor(briefs, ref)), wanted, ref);
  }
  const ref = "rubens-kurlbaum/C1-F01";
  assert.equal(data.briefLine(briefs, data.briefFor(briefs, ref).path), `Read ${briefs.siteUrl}/briefs/${ref}.txt and work on it, following ${briefs.siteUrl}/join.txt.`);
  assert.equal(new URL(data.challengeUrl(ref, "frontier")).searchParams.get("atlas_ref"), ref);
  assert.equal(new URL(data.issuesUrl(ref)).searchParams.get("q"), `"${ref}"`);
});

test("where to start lists are computed and not empty", () => {
  const lists = data.whereToStart(index);
  assert.equal(lists.length, 3);
  for (const list of lists) assert.ok(list.rows.length > 0 && list.rows.length <= 5);
});
