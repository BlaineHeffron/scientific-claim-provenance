"""Breadth-first traversal over dependency edges.

Depth in the dataset is not a strict layering (same-depth, level-skipping and
backward edges exist), so traversal follows edges and keeps a visited set.
"""

from __future__ import annotations

from collections import deque

from .store import FRONTIER, Claim


def traverse(claim: Claim, start: str, direction: str, max_depth: int | None = None) -> dict:
    """Walk upstream (what the node rests on) or downstream (what rests on it)."""
    upstream = direction == "upstream"
    adjacent = claim.into if upstream else claim.out_of
    other_end = "source" if upstream else "target"
    hops = {start: 0}
    queue = deque([start])
    order, edges, terminals = [], [], []
    truncated = False
    while queue:
        node_id = queue.popleft()
        order.append(node_id)
        next_edges = adjacent[node_id]
        if not next_edges:
            terminals.append(node_id)
        elif max_depth is not None and hops[node_id] >= max_depth:
            truncated = True
            continue
        for edge in next_edges:
            edges.append(edge)
            neighbour = edge[other_end]
            if neighbour not in hops:
                hops[neighbour] = hops[node_id] + 1
                queue.append(neighbour)
    return {
        "order": order,
        "hops": hops,
        "edges": edges,
        "terminals": terminals,
        "frontiers": [n for n in order if claim.nodes[n]["type"] == FRONTIER],
        "truncated": truncated,
    }


def path_to_root(claim: Claim, start: str) -> list[dict] | None:
    """Edges of one shortest path from a node to the root; None if unreachable."""
    came_by: dict[str, dict | None] = {start: None}
    queue = deque([start])
    while queue:
        node_id = queue.popleft()
        if node_id == claim.root_node_id:
            path = []
            edge = came_by[node_id]
            while edge is not None:
                path.append(edge)
                edge = came_by[edge["source"]]
            return path[::-1]
        for edge in claim.out_of[node_id]:
            if edge["target"] not in came_by:
                came_by[edge["target"]] = edge
                queue.append(edge["target"])
    return None
