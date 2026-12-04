"""Knowledge-graph queries over the lineage graph.

The lineage graph is a graph database in miniature: nodes are files,
jobs, and datasets, edges are derived-from relations. This module adds
the graph-database questions a metadata platform is asked — who is
connected to this node, what is the shortest path between two nodes, and
what breaks if this node changes — without adding a graph database.
"""
from __future__ import annotations

from collections import deque


class KnowledgeGraph:
    """Read-only graph queries over a LineageGraph."""

    def __init__(self, lineage_graph):
        self._graph = lineage_graph

    def neighbors(self, node_id):
        """One-hop neighbours in both directions, with the relation.

        Returns a sorted list of (other_node_id, direction, relation)
        where direction is "upstream" (other node feeds this node) or
        "downstream" (this node feeds the other node).
        """
        if self._graph.node(node_id) is None:
            raise KeyError(f"unknown node {node_id!r}")
        found = []
        for source_id, relation in self._graph.incoming(node_id):
            found.append((source_id, "upstream", relation))
        for derived_id, relation in self._graph.outgoing(node_id):
            found.append((derived_id, "downstream", relation))
        return sorted(found)

    def shortest_path(self, source_id, target_id):
        """Shortest directed path from source to target, or None.

        Returns the list of node ids from source to target inclusive.
        A path that would revisit a node is never returned: BFS over a
        cycle-safe graph always terminates.
        """
        if self._graph.node(source_id) is None:
            raise KeyError(f"unknown node {source_id!r}")
        if self._graph.node(target_id) is None:
            raise KeyError(f"unknown node {target_id!r}")
        if source_id == target_id:
            return [source_id]
        seen = {source_id}
        queue = deque([(source_id, [source_id])])
        while queue:
            current, path = queue.popleft()
            for nxt, _ in self._graph.outgoing(current):
                if nxt in seen:
                    continue
                if nxt == target_id:
                    return path + [nxt]
                seen.add(nxt)
                queue.append((nxt, path + [nxt]))
        return None

    def impact_set(self, node_id, max_depth=5):
        """Every node transitively derived from this node (change impact).

        Returns node ids nearest first, the same order as
        ``LineageGraph.downstream`` but as a flat id list.
        """
        return [n for n, _, _ in self._graph.downstream(node_id, max_depth)]
