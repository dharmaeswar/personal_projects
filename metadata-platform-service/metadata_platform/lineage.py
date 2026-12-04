"""Lineage graph: where a piece of content came from and what it feeds.

Nodes are files, datasets, or jobs. An edge ``source -> derived`` means
the derived node was produced from the source (an extract job reading a
contract, a report built from an invoice set). The graph refuses edges
that would create a cycle, and answers upstream (what fed this?) and
downstream (what breaks if this changes?) questions with a depth limit
so a single query cannot walk the whole graph.
"""
from __future__ import annotations

from collections import deque


class LineageGraph:
    def __init__(self):
        self._nodes = {}
        self._outgoing = {}
        self._incoming = {}

    def add_node(self, node_id, kind, label=""):
        if node_id in self._nodes:
            raise ValueError(f"node {node_id!r} already exists")
        self._nodes[node_id] = {"kind": kind, "label": label or node_id}
        self._outgoing.setdefault(node_id, set())
        self._incoming.setdefault(node_id, set())
        return self._nodes[node_id]

    def node(self, node_id):
        return self._nodes.get(node_id)

    def add_edge(self, source_id, derived_id, relation="derived_from"):
        if source_id not in self._nodes or derived_id not in self._nodes:
            raise KeyError("both edge endpoints must be nodes first")
        if source_id == derived_id:
            raise ValueError("a node cannot derive from itself")
        if self._reaches(derived_id, source_id):
            raise ValueError(
                f"edge {source_id!r} -> {derived_id!r} would create a cycle"
            )
        self._outgoing[source_id].add((derived_id, relation))
        self._incoming[derived_id].add((source_id, relation))

    def _reaches(self, start, target):
        seen = {start}
        queue = deque([start])
        while queue:
            current = queue.popleft()
            if current == target:
                return True
            for nxt, _ in self._outgoing.get(current, ()):  # outgoing neighbours
                if nxt not in seen:
                    seen.add(nxt)
                    queue.append(nxt)
        return False

    def _walk(self, start, adjacency, max_depth):
        seen = {start}
        result = []
        queue = deque([(start, 0)])
        while queue:
            current, depth = queue.popleft()
            if depth >= max_depth:
                continue
            for nxt, relation in sorted(adjacency.get(current, ())):
                if nxt not in seen:
                    seen.add(nxt)
                    result.append((nxt, relation, depth + 1))
                    queue.append((nxt, depth + 1))
        return result

    def upstream(self, node_id, max_depth=5):
        """Nodes this node was derived from, nearest first."""
        if node_id not in self._nodes:
            raise KeyError(f"unknown node {node_id!r}")
        return self._walk(node_id, self._incoming, max_depth)

    def downstream(self, node_id, max_depth=5):
        """Nodes derived from this node, nearest first (change impact)."""
        if node_id not in self._nodes:
            raise KeyError(f"unknown node {node_id!r}")
        return self._walk(node_id, self._outgoing, max_depth)

    def nodes(self):
        return dict(self._nodes)

    def edges(self):
        """All edges as sorted (source_id, derived_id, relation) tuples."""
        return sorted(
            (source_id, derived_id, relation)
            for source_id, targets in self._outgoing.items()
            for derived_id, relation in targets
        )

    def incoming(self, node_id):
        """Sorted (source_id, relation) pairs feeding this node."""
        if node_id not in self._nodes:
            raise KeyError(f"unknown node {node_id!r}")
        return sorted(self._incoming.get(node_id, ()))

    def outgoing(self, node_id):
        """Sorted (derived_id, relation) pairs fed by this node."""
        if node_id not in self._nodes:
            raise KeyError(f"unknown node {node_id!r}")
        return sorted(self._outgoing.get(node_id, ()))

    def edge_count(self):
        return sum(len(v) for v in self._outgoing.values())
