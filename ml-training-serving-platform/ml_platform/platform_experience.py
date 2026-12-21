"""ML platform experience layer — lineage, feature data quality, promotion gates.

Added Dec 21, 2026 for the Snap Software Engineer, ML Infrastructure,
Level 4, ML Platform Experience role (R0047736). The platform already
trains, registers, serves, and runs agents; this module adds the
developer-experience layer an ML platform team owns:

- **Model lineage** (`LineageGraph`): datasets, feature views, training
  runs, model versions, serving endpoints, and agents as nodes with
  directed "feeds" edges. `ancestors` answers "what produced this
  model?", `impact` answers "what breaks if this dataset changes?",
  and cycles are rejected at insert time so lineage stays a DAG.
- **Feature data-quality gates** (`check_feature_batch`): freshness,
  null rate, schema conformance, and point-in-time correctness
  (a feature value timestamped after its label time is leakage and
  fails the batch) — the checks a feature pipeline runs before a
  training or serving job may consume the data.
- **Orchestration** (`PipelineDAG`): dependency-ordered execution of
  named steps with bounded retries and an idempotency key per step, so
  re-running a failed pipeline does not repeat finished work.
- **Promotion gate** (`evaluate_promotion`): a candidate model version
  may promote only when its lineage is complete (dataset + feature
  view + training run all recorded), every feature batch passed its
  quality gates, and its primary metric beats production by a floor.
  Every refusal names the failed check in plain words.

All data is synthetic and illustrative. Python standard library only;
no real feature store, scheduler, or model is contacted.
"""

from __future__ import annotations

import hashlib
import json
import math
from dataclasses import dataclass, field

NODE_KINDS = ("dataset", "feature_view", "training_run", "model_version",
              "endpoint", "agent")


class LineageError(ValueError):
    """Raised when a lineage edge would break the DAG or reference junk."""


@dataclass
class LineageNode:
    node_id: str
    kind: str
    metadata: dict = field(default_factory=dict)


class LineageGraph:
    """Directed acyclic graph of ML artifacts and what feeds what."""

    def __init__(self):
        self._nodes: dict[str, LineageNode] = {}
        self._parents: dict[str, set[str]] = {}   # node -> direct inputs
        self._children: dict[str, set[str]] = {}  # node -> direct consumers

    def add_node(self, node_id: str, kind: str, **metadata) -> LineageNode:
        if kind not in NODE_KINDS:
            raise LineageError(f"unknown node kind {kind!r}")
        if node_id in self._nodes:
            raise LineageError(f"duplicate node {node_id!r}")
        node = LineageNode(node_id, kind, dict(metadata))
        self._nodes[node_id] = node
        self._parents[node_id] = set()
        self._children[node_id] = set()
        return node

    def add_edge(self, source_id: str, target_id: str) -> None:
        """Record that `source_id` feeds `target_id`. Rejects cycles."""
        for nid in (source_id, target_id):
            if nid not in self._nodes:
                raise LineageError(f"unknown node {nid!r}")
        if source_id == target_id:
            raise LineageError("a node cannot feed itself")
        if source_id in self._descendants(target_id):
            raise LineageError(
                f"edge {source_id!r} -> {target_id!r} would create a cycle")
        self._parents[target_id].add(source_id)
        self._children[source_id].add(target_id)

    def _walk(self, start: str, links: dict[str, set[str]]) -> set[str]:
        seen: set[str] = set()
        stack = list(links[start])
        while stack:
            nid = stack.pop()
            if nid in seen:
                continue
            seen.add(nid)
            stack.extend(links[nid])
        return seen

    def _descendants(self, node_id: str) -> set[str]:
        return self._walk(node_id, self._children)

    def ancestors(self, node_id: str) -> set[str]:
        """Everything that (transitively) produced this artifact."""
        if node_id not in self._nodes:
            raise LineageError(f"unknown node {node_id!r}")
        return self._walk(node_id, self._parents)

    def impact(self, node_id: str) -> set[str]:
        """Everything downstream that a change to this artifact touches."""
        if node_id not in self._nodes:
            raise LineageError(f"unknown node {node_id!r}")
        return self._descendants(node_id)

    def kinds_of(self, node_ids) -> set[str]:
        return {self._nodes[nid].kind for nid in node_ids}

    def fingerprint(self) -> str:
        """Stable hash of graph shape — same lineage, same fingerprint."""
        payload = {
            "nodes": sorted((n.node_id, n.kind) for n in self._nodes.values()),
            "edges": sorted((s, t) for t, ps in self._parents.items()
                            for s in ps),
        }
        return hashlib.sha256(
            json.dumps(payload, sort_keys=True).encode()).hexdigest()


@dataclass
class GateResult:
    name: str
    passed: bool
    detail: str


def check_feature_batch(rows, *, expected_columns, max_null_rate=0.05,
                        max_age_seconds=None, now=None) -> list[GateResult]:
    """Run data-quality gates over one feature batch.

    Each row is a dict with the feature columns plus optional
    `feature_ts` / `label_ts` epoch seconds for the point-in-time
    (leakage) check and `event_ts` for freshness.
    """
    results: list[GateResult] = []
    if not rows:
        return [GateResult("non_empty", False, "batch has no rows")]

    present = set(rows[0]) - {"feature_ts", "label_ts", "event_ts"}
    missing = [c for c in expected_columns if c not in present]
    extra = sorted(present - set(expected_columns))
    results.append(GateResult(
        "schema", not missing,
        f"missing columns {missing}" if missing
        else f"all {len(expected_columns)} expected columns present"
        + (f"; extra {extra}" if extra else "")))

    worst_col, worst_rate = None, 0.0
    for col in expected_columns:
        nulls = sum(1 for r in rows
                    if r.get(col) is None
                    or (isinstance(r.get(col), float) and math.isnan(r[col])))
        rate = nulls / len(rows)
        if rate > worst_rate:
            worst_col, worst_rate = col, rate
    results.append(GateResult(
        "null_rate", worst_rate <= max_null_rate,
        f"worst column {worst_col!r} null rate {worst_rate:.3f} "
        f"(limit {max_null_rate:.3f})" if worst_col
        else "no nulls in expected columns"))

    leaked = sum(1 for r in rows
                 if r.get("feature_ts") is not None
                 and r.get("label_ts") is not None
                 and r["feature_ts"] > r["label_ts"])
    results.append(GateResult(
        "point_in_time", leaked == 0,
        f"{leaked} rows have feature_ts after label_ts (leakage)"
        if leaked else "no feature timestamped after its label"))

    if max_age_seconds is not None and now is not None:
        stamps = [r["event_ts"] for r in rows if r.get("event_ts") is not None]
        if stamps:
            age = now - max(stamps)
            results.append(GateResult(
                "freshness", age <= max_age_seconds,
                f"newest event is {age:.0f}s old (limit {max_age_seconds:.0f}s)"))
        else:
            results.append(GateResult(
                "freshness", False, "no event_ts values to check freshness"))
    return results


class PipelineDAG:
    """Dependency-ordered step runner with retries and idempotency.

    Steps are callables taking no arguments and returning a value.
    A step that already succeeded under the same idempotency key is
    skipped on re-run, so a restarted pipeline resumes instead of
    repeating finished (possibly side-effecting) work.
    """

    def __init__(self, max_retries=2):
        self._steps: dict[str, tuple] = {}  # name -> (fn, deps, key)
        self._done: dict[str, object] = {}   # idempotency key -> result
        self.max_retries = max_retries

    def add_step(self, name, fn, depends_on=(), idempotency_key=None):
        if name in self._steps:
            raise ValueError(f"duplicate step {name!r}")
        self._steps[name] = (fn, tuple(depends_on),
                             idempotency_key or name)

    def _order(self) -> list[str]:
        order, state = [], {}

        def visit(name, path):
            mark = state.get(name)
            if mark == "done":
                return
            if mark == "open":
                raise ValueError(f"dependency cycle: {' -> '.join(path + [name])}")
            if name not in self._steps:
                raise ValueError(f"unknown dependency {name!r}")
            state[name] = "open"
            for dep in self._steps[name][1]:
                visit(dep, path + [name])
            state[name] = "done"
            order.append(name)

        for name in self._steps:
            visit(name, [])
        return order

    def run(self) -> dict:
        """Execute in dependency order; returns {step_name: result}."""
        results = {}
        for name in self._order():
            fn, _deps, key = self._steps[name]
            if key in self._done:
                results[name] = self._done[key]
                continue
            last_error = None
            for _attempt in range(self.max_retries + 1):
                try:
                    value = fn()
                    break
                except Exception as exc:  # retry transient step failures
                    last_error = exc
            else:
                raise RuntimeError(
                    f"step {name!r} failed after {self.max_retries + 1} "
                    f"attempts: {last_error}") from last_error
            self._done[key] = value
            results[name] = value
        return results


def evaluate_promotion(graph: LineageGraph, model_version_id: str, *,
                       gate_results, candidate_metric: float,
                       production_metric: float,
                       min_improvement: float = 0.0) -> GateResult:
    """Decide whether a candidate model version may promote.

    Refusals name every failed check: incomplete lineage (no dataset,
    feature view, or training run upstream), a failed data-quality
    gate, or a metric that does not beat production by the floor.
    """
    failures = []
    upstream_kinds = graph.kinds_of(graph.ancestors(model_version_id))
    for required in ("dataset", "feature_view", "training_run"):
        if required not in upstream_kinds:
            failures.append(f"lineage missing a {required} upstream")
    for gate in gate_results:
        if not gate.passed:
            failures.append(f"data-quality gate {gate.name!r} failed: "
                            f"{gate.detail}")
    if candidate_metric < production_metric + min_improvement:
        failures.append(
            f"metric {candidate_metric:.4f} does not beat production "
            f"{production_metric:.4f} by {min_improvement:.4f}")
    if failures:
        return GateResult("promotion", False, "; ".join(failures))
    return GateResult(
        "promotion", True,
        f"lineage complete, {len(gate_results)} data-quality gates passed, "
        f"metric {candidate_metric:.4f} beats production "
        f"{production_metric:.4f}")
