#!/usr/bin/env python3

import re
from html.parser import HTMLParser
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class SiteParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.ids = set()
        self.views = set()
        self.scripts = []
        self.styles = []
        self.loads = []
        self.routes = set()
        self.files = set()
        self.lang = None
        self.buttons = 0

    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        if tag == "html":
            self.lang = values.get("lang")
        if values.get("id"):
            assert values["id"] not in self.ids, f"duplicate id {values['id']}"
            self.ids.add(values["id"])
        if values.get("data-view"):
            assert values["data-view"] not in self.views, f"duplicate view {values['data-view']}"
            self.views.add(values["data-view"])
        if tag == "script" and values.get("src"):
            self.scripts.append(values["src"])
            assert values.get("type") == "module"
        if tag == "link" and values.get("rel") == "stylesheet":
            self.styles.append(values.get("href"))
        if tag == "link":
            self.loads.append(values.get("href", ""))
        if values.get("src"):
            self.loads.append(values["src"])
        if tag == "a":
            href = values.get("href", "")
            if href.startswith("#/"):
                self.routes.add(href)
            elif not href.startswith(("http", "#")):
                self.files.add(href)
        if tag == "button":
            self.buttons += 1


parser = SiteParser()
parser.feed((ROOT / "index.html").read_text(encoding="utf-8"))
assert parser.lang == "en"
assert parser.views == {
    "home", "frontiers", "claims", "claim", "node", "method", "contribute", "notfound",
}
for required in {
    "main", "claim-head", "claim-rest", "explorer", "graph-stage", "graph-columns", "edge-layer",
    "inspector", "inspector-content", "node-search", "type-filter", "sensitivity-filters",
    "node-status", "sensitivity-status", "review-status", "proposal-status", "contribute-copy",
    "method", "contribute",
}:
    assert required in parser.ids, required
assert parser.scripts == ["app.js"]
assert parser.styles == ["styles.css"]
assert parser.buttons >= 2
assert parser.routes == {"#/", "#/frontiers", "#/claims", "#/method", "#/contribute"}
for load in parser.loads:
    assert not re.match(r"(https?:)?//", load), f"external resource {load}"
assert not re.search(r"@import|url\(", (ROOT / "styles.css").read_text(encoding="utf-8"))
for relative in [*parser.scripts, *parser.styles, *parser.files, "data/claims.json", "join.txt"]:
    assert (ROOT / relative).is_file(), relative

# Every module reachable from app.js exists, and every module in js/ is reachable.
modules, pending = {}, [ROOT / "app.js"]
while pending:
    path = pending.pop()
    if path in modules:
        continue
    assert path.is_file(), path
    modules[path] = path.read_text(encoding="utf-8")
    for target in re.findall(r'^(?:import|export)\b[^;]*?from "([^"]+)"', modules[path], re.M):
        assert target.startswith("."), f"non-relative import {target} in {path.name}"
        pending.append((path.parent / target).resolve())
assert set((ROOT / "js").rglob("*.js")) <= set(modules)
for path, js in modules.items():
    for banned in ("innerHTML", "outerHTML", "insertAdjacentHTML", "document.write"):
        assert banned not in js, f"{banned} in {path.name}"
    for target in re.findall(r'fetch\("([^"]+)"', js):
        assert not target.startswith("http"), f"external fetch in {path.name}"
assert any('fetch("data/claims.json")' in js for js in modules.values())
assert "dependency → dependent claim" in (ROOT / "data/claims.json").read_text(encoding="utf-8")
print("site_structure_validation=PASS")
