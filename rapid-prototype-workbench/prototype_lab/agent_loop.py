"""Agent loop: a LangGraph-style graph that builds a prototype from a brief.

The loop models the graph shape Kensho's AI-centric web apps use: a
small state machine of nodes joined by conditional edges, with a
stream of step events an AI SDK-style client can render as the run
progresses.

Nodes: plan -> scaffold -> validate -> decide.
Edges: validate passes -> decide; validate fails -> plan again (one
retry), then the run stops with a failure instead of looping forever.

The "planner" is a deterministic stand-in, not a model call: it reads
the idea brief and derives the prototype plan (API routes, pipeline
stages, frontend page, build estimate) from the brief's own words.
No network calls, no model calls, no credentials. Every step is
traced through the observability module, so a run's spans, scores
and metrics can be read back exactly.
"""

from __future__ import annotations

from .feedback import decide
from .observability import ErrorCapture, Metrics, Tracer

MAX_RETRIES = 1

NODES = ("plan", "scaffold", "validate", "decide")

EDGES = {
    "plan": ["scaffold"],
    "scaffold": ["validate"],
    "validate": ["decide", "plan"],  # pass -> decide, fail -> plan (retry)
    "decide": [],
}


def graph_definition():
    """The graph as data: nodes and their outgoing edges."""
    return {"nodes": list(NODES), "edges": {k: list(v) for k, v in EDGES.items()}}


def plan_from_brief(idea, attempt=0):
    """Derive a prototype plan from the brief. Deterministic, no model call.

    A retry (attempt > 0) shortens the build estimate and drops the
    riskiest pipeline stage, so the re-plan is a real change, not a
    repeat of the same plan.
    """
    routes = [
        ("GET", "/api/health"),
        ("GET", "/api/items"),
        ("POST", "/api/items"),
        ("POST", "/api/feedback"),
    ]
    stages = ["ingest", "validate", "dedupe", "aggregate"]
    if attempt > 0:
        stages = ["ingest", "validate", "aggregate"]
    words = len((idea.problem + " " + idea.hypothesis).split())
    build_minutes = min(120 + words, 300) if attempt == 0 else 90
    return {
        "idea_slug": idea.slug,
        "name": idea.title,
        "api_routes": [f"{m} {p}" for m, p in routes],
        "pipeline_stages": stages,
        "frontend_page": f"/prototypes/{idea.slug}",
        "build_minutes": build_minutes,
        "attempt": attempt,
    }


def _route_string(route):
    """One route as 'METHOD /path', whether stored as a dict or a tuple."""
    if isinstance(route, dict):
        return f"{route['method']} {route['path']}"
    method, path = route
    return f"{method} {path}"


def validate_prototype(plan, prototype):
    """Check a scaffolded prototype against its plan. Returns a list of problems (empty = pass)."""
    problems = []
    if prototype is None:
        return ["no prototype was scaffolded"]
    expected_routes = {r for r in plan["api_routes"]}
    actual_routes = {_route_string(r) for r in prototype.api_routes}
    missing = sorted(expected_routes - actual_routes)
    if missing:
        problems.append(f"missing API routes: {', '.join(missing)}")
    missing_stages = [s for s in plan["pipeline_stages"] if s not in prototype.pipeline_stages]
    if missing_stages:
        problems.append(f"missing pipeline stages: {', '.join(missing_stages)}")
    if not prototype.frontend_page:
        problems.append("frontend page is empty")
    if prototype.build_minutes > 5 * 24 * 60:
        problems.append("build estimate over 5 days is not a prototype")
    return problems


class AgentLoop:
    """Run the plan -> scaffold -> validate -> decide graph for one idea."""

    def __init__(self, ideas, prototypes, pipeline):
        self.ideas = ideas
        self.prototypes = prototypes
        self.pipeline = pipeline
        self.tracer = Tracer()
        self.metrics = Metrics()
        self.errors = ErrorCapture()

    def run(self, idea_slug):
        """Run the graph. Returns (events, final_state).

        Events are AI SDK-style stream events: step-start / step-finish
        per node, plus a final run-finish event. The final state carries
        the plan, the prototype slug, the validation result and the
        iterate/pivot/kill decision (or not_enough_data).
        """
        idea = self.ideas.get(idea_slug)
        if idea is None:
            raise ValueError(f"unknown idea {idea_slug!r}")
        events = []
        state = {"idea_slug": idea_slug, "attempt": 0, "status": "running",
                 "plan": None, "prototype_slug": None, "problems": [],
                 "decision": None, "decision_reason": None}
        trace = self.tracer.start_span("agent_loop.run", {"idea_slug": idea_slug})
        self.metrics.increment("agent_loop_runs_total")

        def emit(event_type, node, detail=None):
            event = {"type": event_type, "node": node}
            if detail is not None:
                event["detail"] = detail
            events.append(event)
            return event

        while True:
            # --- plan ---
            emit("step-start", "plan", {"attempt": state["attempt"]})
            with self.tracer.span("plan", parent=trace) as span:
                state["plan"] = plan_from_brief(idea, attempt=state["attempt"])
                span.set_output({"routes": len(state["plan"]["api_routes"]),
                                 "stages": len(state["plan"]["pipeline_stages"])})
            emit("step-finish", "plan", {"build_minutes": state["plan"]["build_minutes"]})

            # --- scaffold ---
            emit("step-start", "scaffold")
            with self.tracer.span("scaffold", parent=trace) as span:
                if state["attempt"] > 0:
                    # A re-plan rebuilds: retire the failed attempt first,
                    # so the store's one-live-prototype rule still holds.
                    existing = self.prototypes.get(idea_slug)
                    if existing is not None and existing.status != "retired":
                        self.prototypes.set_status(idea_slug, "retired")
                proto = self.prototypes.scaffold(
                    idea, name=state["plan"]["name"],
                    build_minutes=state["plan"]["build_minutes"])
                state["prototype_slug"] = proto.slug
                span.set_output({"prototype_slug": proto.slug})
            emit("step-finish", "scaffold", {"prototype_slug": proto.slug})

            # --- validate ---
            emit("step-start", "validate")
            with self.tracer.span("validate", parent=trace) as span:
                state["problems"] = validate_prototype(state["plan"], proto)
                span.set_output({"problems": state["problems"]})
            emit("step-finish", "validate", {"problems": state["problems"]})

            if not state["problems"]:
                break
            self.metrics.increment("agent_loop_retries_total")
            self.errors.capture(
                ValueError(f"validation failed: {'; '.join(state['problems'])}"),
                {"node": "validate", "idea_slug": idea_slug,
                 "attempt": state["attempt"]})
            if state["attempt"] >= MAX_RETRIES:
                state["status"] = "failed"
                break
            state["attempt"] += 1

        if state["status"] != "failed":
            # --- decide ---
            emit("step-start", "decide")
            with self.tracer.span("decide", parent=trace) as span:
                metrics = self.pipeline.metrics(state["prototype_slug"])
                decision, reason = decide(metrics)
                state["decision"] = decision
                state["decision_reason"] = reason
                state["status"] = "done"
                span.set_output({"decision": decision})
                self.tracer.score(trace, "decision_confidence",
                                  1.0 if decision != "not_enough_data" else 0.0,
                                  f"decision: {decision}")
            emit("step-finish", "decide", {"decision": decision})
            self.metrics.increment(f"agent_loop_decisions_{decision}_total")

        self.tracer.end_span(trace, status=state["status"])
        emit("run-finish", None, {"status": state["status"],
                                  "decision": state["decision"]})
        return events, state
