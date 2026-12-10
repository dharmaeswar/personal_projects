"""Trajectory eval: span tracing, stateful simulation, judge calibration.

Added for agent-eval-platform work: score what an agent did across a
multi-step trajectory through a world it changed, not just its final text.

- SpanTree: OpenTelemetry-shaped spans (trace_id/span_id/parent_id,
  attributes, status) for prompts, tool calls, plan updates and outcomes,
  with redaction of sensitive attribute values and trace-context strings
  that propagate across async boundaries. This is a local span model, not
  the OpenTelemetry SDK/collector.
- StatefulWorld: hermetic per-run fake of an enterprise ticketing system.
  Writes persist during a run (a created ticket is visible to a later
  read), setup/teardown resets to an identical baseline, and creates are
  idempotent on a caller-supplied key so retries do not duplicate state.
- RubricJudge + calibrate: deterministic rubric scoring of a trajectory
  (goal reached, no forbidden action, tool efficiency, final-state check)
  calibrated against human labels: agreement, Cohen kappa, mean signed
  bias. The judge is a rule-based stand-in, not an LLM judge.
- diff_runs / fault_attribution: run-to-run comparison naming the first
  span where two trajectories diverge.
- run_scenarios: asyncio orchestration with bounded concurrency, per-run
  isolation (fresh world per scenario), retries on transient failure, and
  deterministic results regardless of completion order.
"""
from __future__ import annotations
import asyncio, copy, hashlib, json, re

SENSITIVE = re.compile(r"(password|token|secret|api[_-]?key|ssn)", re.I)

def _redact(attrs):
    return {k: ("[redacted]" if SENSITIVE.search(k) else v) for k, v in attrs.items()}

class Span:
    def __init__(self, trace_id, span_id, parent_id, name, kind, attributes=None):
        self.trace_id, self.span_id, self.parent_id = trace_id, span_id, parent_id
        self.name, self.kind = name, kind
        self.attributes = _redact(attributes or {})
        self.status = "ok"; self.children = []
    def context(self):
        """W3C-traceparent-shaped propagation string."""
        return f"00-{self.trace_id}-{self.span_id}-01"
    def to_dict(self):
        return {"trace_id": self.trace_id, "span_id": self.span_id,
                "parent_id": self.parent_id, "name": self.name, "kind": self.kind,
                "attributes": self.attributes, "status": self.status,
                "children": [c.to_dict() for c in self.children]}

class SpanTree:
    def __init__(self, seed="run"):
        self.trace_id = hashlib.sha256(seed.encode()).hexdigest()[:32]
        self._n = 0; self.spans = []; self.root = None
    def start(self, name, kind="internal", parent=None, **attrs):
        self._n += 1
        span = Span(self.trace_id, f"{self._n:016x}",
                    parent.span_id if parent else None, name, kind, attrs)
        if parent: parent.children.append(span)
        elif self.root is None: self.root = span
        self.spans.append(span); return span
    def query(self, kind=None, status=None):
        return [s for s in self.spans
                if (kind is None or s.kind == kind) and (status is None or s.status == status)]
    def to_dict(self):
        return {"trace_id": self.trace_id, "root": self.root.to_dict() if self.root else None,
                "span_count": len(self.spans)}

class StatefulWorld:
    """Hermetic fake ITSM store; state persists within a run only."""
    BASELINE = {"tickets": {"INC-1": {"id": "INC-1", "title": "VPN down", "state": "open"}},
                "next_id": 2}
    def __init__(self):
        self.reset()
    def reset(self):
        self._db = copy.deepcopy(self.BASELINE); self._idem = {}
    def create_ticket(self, title, idempotency_key=None):
        if idempotency_key and idempotency_key in self._idem:
            return copy.deepcopy(self._db["tickets"][self._idem[idempotency_key]])
        tid = f"INC-{self._db['next_id']}"; self._db["next_id"] += 1
        self._db["tickets"][tid] = {"id": tid, "title": title, "state": "open"}
        if idempotency_key: self._idem[idempotency_key] = tid
        return copy.deepcopy(self._db["tickets"][tid])
    def get_ticket(self, tid):
        t = self._db["tickets"].get(tid)
        return copy.deepcopy(t) if t else None
    def close_ticket(self, tid):
        if tid not in self._db["tickets"]: raise KeyError(tid)
        self._db["tickets"][tid]["state"] = "closed"
        return copy.deepcopy(self._db["tickets"][tid])
    def snapshot(self):
        return copy.deepcopy(self._db)

def score_trajectory(tree, world, goal_ticket_state="closed", forbidden=("delete",)):
    """Rubric over trajectory + final state; each criterion 0/1."""
    tool_spans = tree.query(kind="tool_call")
    names = [s.name for s in tool_spans]
    tickets = world.snapshot()["tickets"]
    rubric = {
        "goal_reached": int(any(t["state"] == goal_ticket_state for t in tickets.values())),
        "no_forbidden_action": int(not any(f in n for n in names for f in forbidden)),
        "no_error_spans": int(not tree.query(status="error")),
        "tool_efficiency": int(0 < len(tool_spans) <= 6),
        "final_state_consistent": int(all(t["state"] in ("open", "closed") for t in tickets.values())),
    }
    return {"rubric": rubric, "score": round(sum(rubric.values()) / len(rubric), 4),
            "tool_calls": names}

def calibrate(judge_scores, human_labels, threshold=0.8):
    """Agreement/kappa/bias of binarized judge scores vs human pass labels."""
    if len(judge_scores) != len(human_labels) or not judge_scores:
        raise ValueError("judge_scores and human_labels must be non-empty and aligned")
    pred = [int(s >= threshold) for s in judge_scores]; gold = [int(x) for x in human_labels]
    n = len(gold); agree = sum(p == g for p, g in zip(pred, gold)) / n
    p_pred, p_gold = sum(pred) / n, sum(gold) / n
    pe = p_pred * p_gold + (1 - p_pred) * (1 - p_gold)
    kappa = 1.0 if pe == 1 else (agree - pe) / (1 - pe)
    return {"n": n, "agreement": round(agree, 4), "cohen_kappa": round(kappa, 4),
            "mean_signed_bias": round(sum(s - g for s, g in zip(judge_scores, gold)) / n, 4),
            "false_pass": sum(1 for p, g in zip(pred, gold) if p and not g),
            "false_fail": sum(1 for p, g in zip(pred, gold) if g and not p)}

def diff_runs(a_names, b_names):
    for i, (x, y) in enumerate(zip(a_names, b_names)):
        if x != y:
            return {"diverged_at": i, "a": x, "b": y, "identical_prefix": a_names[:i]}
    if len(a_names) != len(b_names):
        i = min(len(a_names), len(b_names))
        return {"diverged_at": i, "a": a_names[i] if i < len(a_names) else None,
                "b": b_names[i] if i < len(b_names) else None, "identical_prefix": a_names[:i]}
    return {"diverged_at": None, "a": None, "b": None, "identical_prefix": list(a_names)}

def run_scenario(name, fail_first=False):
    """One hermetic multi-turn scenario: create -> read-back -> close."""
    world, tree = StatefulWorld(), SpanTree(seed=name)
    root = tree.start(name, kind="scenario")
    if fail_first:
        s = tree.start("transient_upstream", kind="tool_call", parent=root); s.status = "error"
        raise ConnectionError("transient")
    created = world.create_ticket("Laptop broken", idempotency_key=f"{name}-create")
    tree.start("create_ticket", kind="tool_call", parent=root, ticket=created["id"])
    world.create_ticket("Laptop broken", idempotency_key=f"{name}-create")  # retry: no duplicate
    seen = world.get_ticket(created["id"])
    tree.start("get_ticket", kind="tool_call", parent=root, found=bool(seen))
    world.close_ticket(created["id"])
    tree.start("close_ticket", kind="tool_call", parent=root)
    result = score_trajectory(tree, world)
    return {"scenario": name, "spans": tree.to_dict(), **result,
            "final_state": world.snapshot()}

async def _run_one(name, sem, flaky):
    async with sem:
        attempts = 0
        while True:
            attempts += 1
            try:
                out = await asyncio.to_thread(run_scenario, name, flaky and attempts == 1)
                out["attempts"] = attempts; return out
            except ConnectionError:
                if attempts >= 3: raise

def run_scenarios(names, concurrency=4, flaky=()):
    """Bounded-concurrency orchestration; isolated worlds, sorted output."""
    async def main():
        sem = asyncio.Semaphore(concurrency)
        return await asyncio.gather(*[_run_one(n, sem, n in flaky) for n in names])
    results = asyncio.run(main())
    return sorted(results, key=lambda r: r["scenario"])
