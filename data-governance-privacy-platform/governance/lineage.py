"""Data lineage: where every dataset and column came from, and what it feeds.

Implements the data-lineage capability the U.S. Bank Sr. Data
Governance Platform Engineer role asks for: end-to-end lineage across
hybrid / multi-cloud workloads, so a steward can answer "what breaks
if this column changes?" before the change ships.

Local simulation, standard library only: the graph is in-memory nodes
(``dataset.column`` strings) and edges (one job's transform from an
upstream node to a downstream node). There is no real lineage harvester
or OpenLineage collector here. The point is the graph logic — transitive
upstream/downstream tracing, impact analysis, and cycle detection —
tested end to end.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Set


@dataclass(frozen=True)
class LineageEdge:
    """One transform: ``upstream`` flows into ``downstream`` via ``job``."""

    upstream: str
    downstream: str
    job: str
    transform: str = ""


class LineageGraph:
    """Directed graph of dataset/column lineage."""

    def __init__(self) -> None:
        self._edges: List[LineageEdge] = []
        self._downstream: Dict[str, List[LineageEdge]] = {}
        self._upstream: Dict[str, List[LineageEdge]] = {}

    def add_edge(self, upstream: str, downstream: str, job: str,
                 transform: str = "") -> LineageEdge:
        """Register one lineage edge; a self-edge is rejected."""
        if upstream == downstream:
            raise ValueError(f"self-edge not allowed: {upstream!r}")
        edge = LineageEdge(upstream, downstream, job, transform)
        if edge in self._edges:
            return edge
        self._edges.append(edge)
        self._downstream.setdefault(upstream, []).append(edge)
        self._upstream.setdefault(downstream, []).append(edge)
        return edge

    @property
    def edges(self) -> List[LineageEdge]:
        return list(self._edges)

    def nodes(self) -> List[str]:
        seen: Set[str] = set()
        for edge in self._edges:
            seen.add(edge.upstream)
            seen.add(edge.downstream)
        return sorted(seen)

    def _walk(self, start: str, adjacency: Dict[str, List[LineageEdge]]) -> List[str]:
        """Transitive closure from ``start`` over one direction of edges."""
        visited: Set[str] = set()
        queue: deque = deque([start])
        while queue:
            node = queue.popleft()
            for edge in adjacency.get(node, []):
                nxt = edge.downstream if adjacency is self._downstream else edge.upstream
                if nxt not in visited and nxt != start:
                    visited.add(nxt)
                    queue.append(nxt)
        return sorted(visited)

    def upstream_of(self, node: str) -> List[str]:
        """Every node that feeds into ``node``, directly or transitively."""
        return self._walk(node, self._upstream)

    def downstream_of(self, node: str) -> List[str]:
        """Every node ``node`` feeds into, directly or transitively."""
        return self._walk(node, self._downstream)

    def jobs_between(self, upstream: str, downstream: str) -> List[str]:
        """Jobs on the path from ``upstream`` to ``downstream`` (BFS order)."""
        path = self.path(upstream, downstream)
        if not path:
            return []
        jobs: List[str] = []
        for i in range(len(path) - 1):
            for edge in self._downstream.get(path[i], []):
                if edge.downstream == path[i + 1] and edge.job not in jobs:
                    jobs.append(edge.job)
        return jobs

    def path(self, upstream: str, downstream: str) -> List[str]:
        """Shortest node path from ``upstream`` to ``downstream``; [] if none."""
        if upstream == downstream:
            return [upstream]
        prev: Dict[str, Optional[str]] = {upstream: None}
        queue: deque = deque([upstream])
        while queue:
            node = queue.popleft()
            for edge in self._downstream.get(node, []):
                if edge.downstream not in prev:
                    prev[edge.downstream] = node
                    if edge.downstream == downstream:
                        out: List[str] = [downstream]
                        while prev[out[-1]] is not None:
                            out.append(prev[out[-1]])  # type: ignore[arg-type]
                        return list(reversed(out))
                    queue.append(edge.downstream)
        return []

    def has_cycle(self) -> bool:
        """True if any node can reach itself through the graph."""
        for node in self.nodes():
            # A plain downstream walk excludes the start node itself, so
            # check reachability from each direct successor instead.
            for edge in self._downstream.get(node, []):
                if node in self.downstream_of(edge.downstream):
                    return True
                if edge.downstream == node:
                    return True
        return False

    def impact(self, changed: str,
               restricted_nodes: Sequence[str] = ()) -> Dict[str, object]:
        """Impact analysis for changing ``changed``.

        Returns the downstream nodes and jobs affected, and flags any
        restricted (PII) column downstream of the change — the case a
        steward must review before the change ships.
        """
        downstream = self.downstream_of(changed)
        jobs: List[str] = []
        for node in [changed] + downstream:
            for edge in self._downstream.get(node, []):
                if edge.job not in jobs:
                    jobs.append(edge.job)
        restricted = sorted(set(downstream) & set(restricted_nodes))
        datasets = sorted({n.split(".")[0] for n in downstream})
        return {
            "changed": changed,
            "downstream_nodes": downstream,
            "downstream_datasets": datasets,
            "affected_jobs": sorted(jobs),
            "restricted_downstream": restricted,
            "needs_steward_review": bool(restricted),
        }
