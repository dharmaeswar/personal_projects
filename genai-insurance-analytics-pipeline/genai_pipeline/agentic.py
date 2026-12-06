"""Agentic claims-servicing layer for the GenAI insurance pipeline.

A deterministic, offline stand-in for the agentic AI surface in the
Manulife / John Hancock Senior ML Engineer posting: retrieval over
insurance documents, structured tool use, orchestration, event-driven
runs, human-in-the-loop approval, and AI evaluation / observability.

A real deployment wires the same interfaces to a hosted LLM, Azure AI
Search, and a LangGraph / Microsoft Agent Framework / MCP agent
runtime; here every step is a seeded, rule-based policy so runs are
reproducible offline with no API key. Nothing here is production
traffic and no claim about any real insurer's systems is made.
"""

import re
import time

# ---------------------------------------------------------------------------
# Knowledge base: seeded insurance documents the agent retrieves from.
# ---------------------------------------------------------------------------

KNOWLEDGE_DOCS = [
    {"doc_id": "POL-STD-001",
     "title": "Short-term disability policy wording",
     "text": "Short-term disability benefits begin after a 7 day elimination "
             "period. The maximum benefit period is 26 weeks. Benefits pay "
             "60 percent of weekly earnings up to a weekly maximum of 1500 dollars."},
    {"doc_id": "POL-LTD-002",
     "title": "Long-term disability policy wording",
     "text": "Long-term disability benefits begin after a 90 day elimination "
             "period. The maximum benefit period extends to age 65. Benefits pay "
             "60 percent of monthly earnings up to a monthly maximum of 10000 dollars."},
    {"doc_id": "POL-LIFE-003",
     "title": "Group life policy wording",
     "text": "Group life coverage pays a lump sum equal to 1 times annual salary "
             "on proof of death. Claims must be filed within 12 months of the "
             "date of death. Accidental death doubles the benefit to 2 times salary."},
    {"doc_id": "GUIDE-CLAIMS-004",
     "title": "Claims handling guide",
     "text": "A claim status is approved, denied, or pending. Every claim decision cites the policy document and the claim record. "
             "Decisions above 10000 dollars require a human reviewer before any "
             "payment recommendation is sent. Missing documents pause the claim "
             "and the handler requests them from the employer."},
    {"doc_id": "GUIDE-PREMIUM-005",
     "title": "Premium and billing guide",
     "text": "Premiums are billed monthly per covered life. A policy lapses after "
             "31 days without payment. Reinstatement requires back premiums plus "
             "proof of continued insurability."},
]

STOPWORDS = {
    "the", "a", "an", "is", "are", "was", "were", "what", "how", "when",
    "does", "do", "for", "of", "on", "in", "to", "and", "or", "my", "it",
    "after", "before", "with", "by", "at", "from", "that", "this", "which",
    "claim", "policy", "please", "tell", "me", "about", "can", "i", "get",
}

TOKEN_RE = re.compile(r"[a-z0-9]+")


def _tokens(text):
    tokens = []
    for token in TOKEN_RE.findall(text.lower()):
        if token in STOPWORDS:
            continue
        # light stemming so "premium" matches "premiums", "benefits" -> "benefit"
        if len(token) > 3 and token.endswith("s"):
            token = token[:-1]
        tokens.append(token)
    return tokens


def retrieve(query, docs=None, top_k=3):
    """Rank knowledge docs by token overlap with the question.

    Returns hits with doc id, title, score and the matched terms, so
    every cited fact can be traced back to a document.
    """
    docs = KNOWLEDGE_DOCS if docs is None else docs
    query_tokens = set(_tokens(query))
    scored = []
    for doc in docs:
        doc_tokens = set(_tokens(doc["text"]))
        matched = query_tokens & doc_tokens
        if matched:
            scored.append({"doc_id": doc["doc_id"], "title": doc["title"],
                           "text": doc["text"], "score": len(matched),
                           "matched_terms": sorted(matched)})
    scored.sort(key=lambda h: (-h["score"], h["doc_id"]))
    return scored[:top_k]


# ---------------------------------------------------------------------------
# Structured tool use: typed registry, scope-checked, audited.
# ---------------------------------------------------------------------------

class ToolRegistry:
    """Tools an agent may call. Deny by default; every call is audited."""

    def __init__(self):
        self._tools = {}
        self.audit_log = []

    def register(self, name, description, scopes, func):
        self._tools[name] = {"description": description,
                             "scopes": set(scopes), "func": func}

    def list_tools(self):
        return [{"name": name, "description": t["description"],
                 "scopes": sorted(t["scopes"])}
                for name, t in sorted(self._tools.items())]

    def call(self, name, scopes, **kwargs):
        started = time.perf_counter()
        if name not in self._tools:
            entry = {"tool": name, "allowed": False,
                     "reason": "unknown tool", "args": kwargs}
            self.audit_log.append(entry)
            return {"ok": False, "error": "unknown tool", "audit": entry}
        tool = self._tools[name]
        if not set(scopes) & tool["scopes"]:
            entry = {"tool": name, "allowed": False,
                     "reason": "scope denied", "args": kwargs}
            self.audit_log.append(entry)
            return {"ok": False, "error": "scope denied", "audit": entry}
        try:
            result = tool["func"](**kwargs)
        except Exception as exc:  # noqa: BLE001 - surfaced as a tool error
            entry = {"tool": name, "allowed": True,
                     "reason": f"tool error: {exc}", "args": kwargs}
            self.audit_log.append(entry)
            return {"ok": False, "error": str(exc), "audit": entry}
        entry = {"tool": name, "allowed": True, "reason": "ok",
                 "args": kwargs,
                 "latency_ms": round((time.perf_counter() - started) * 1000, 2)}
        self.audit_log.append(entry)
        return {"ok": True, "result": result, "audit": entry}


def build_registry(claims, policies, premiums):
    """Tool set over the seeded warehouse rows (dicts keyed by id)."""
    registry = ToolRegistry()

    def lookup_policy(policy_id):
        row = policies.get(policy_id)
        if row is None:
            raise ValueError(f"unknown policy {policy_id}")
        return dict(row)

    def claim_summary(claim_id):
        row = claims.get(claim_id)
        if row is None:
            raise ValueError(f"unknown claim {claim_id}")
        return {"claim_id": row["claim_id"], "policy_id": row["policy_id"],
                "product": row["product"], "amount": row["amount"],
                "duration_days": row["duration_days"],
                "status": row["status"]}

    def premium_summary(policy_id):
        rows = [r for r in premiums if r["policy_id"] == policy_id]
        if not rows:
            raise ValueError(f"no premiums for policy {policy_id}")
        return {"policy_id": policy_id, "months": len(rows),
                "total_premium": round(sum(r["amount"] for r in rows), 2)}

    registry.register("lookup_policy",
                      "Fetch one policy row by policy id.",
                      ["claims:read"], lookup_policy)
    registry.register("claim_summary",
                      "Fetch amount, duration and status for one claim.",
                      ["claims:read"], claim_summary)
    registry.register("premium_summary",
                      "Total premiums collected for one policy.",
                      ["claims:read", "billing:read"], premium_summary)
    return registry


# ---------------------------------------------------------------------------
# Orchestration: plan -> retrieve -> tools -> compose -> validate.
# Human-in-the-loop: high-value recommendations pause for approval.
# ---------------------------------------------------------------------------

APPROVAL_THRESHOLD = 10000.0


def _plan(question):
    """Pick tools from the question's intent words (deterministic plan)."""
    lowered = question.lower()
    tools = []
    if "claim" in lowered:
        tools.append("claim_summary")
    if "policy" in lowered or "coverage" in lowered or "benefit" in lowered:
        tools.append("lookup_policy")
    if "premium" in lowered:
        tools.append("premium_summary")
    if not tools:
        # No tool matches the question and no id was given: answer from
        # retrieved documents only, no tool call is attempted.
        tools = []
    return tools


def _extract_ids(question):
    """Claim ids look like C0001, policy ids like P0001."""
    return {"claim_id": (re.findall(r"C\d{4}", question) or [None])[0],
            "policy_id": (re.findall(r"P\d{4}", question) or [None])[0]}


def run_agent(question, claims, policies, premiums, scopes=("claims:read",)):
    """Run one agentic turn and return the run record with its trace.

    The composer answers only from retrieved documents and tool
    outputs, cites one document per claim, and the validator re-checks
    every number in the answer against those sources. A payment
    recommendation at or above APPROVAL_THRESHOLD pauses the run with
    status ``awaiting_approval`` until a human resolves it.
    """
    trace = []
    started = time.perf_counter()

    def span(name, **detail):
        entry = {"step": name, "ms": round(
            (time.perf_counter() - started) * 1000, 2)}
        entry.update(detail)
        trace.append(entry)
        return entry

    ids = _extract_ids(question)
    plan = _plan(question)
    span("plan", tools=plan, ids=ids)

    hits = retrieve(question)
    span("retrieve", hits=[h["doc_id"] for h in hits],
         top_score=hits[0]["score"] if hits else 0)

    registry = build_registry(claims, policies, premiums)
    tool_outputs = {}
    for name in plan:
        args = {}
        if name == "claim_summary" and ids["claim_id"]:
            args = {"claim_id": ids["claim_id"]}
        elif name in ("lookup_policy", "premium_summary") and ids["policy_id"]:
            args = {"policy_id": ids["policy_id"]}
        elif name == "lookup_policy" and ids["claim_id"]:
            args = {"policy_id": claims[ids["claim_id"]]["policy_id"]}
        elif name == "premium_summary" and ids["claim_id"]:
            args = {"policy_id": claims[ids["claim_id"]]["policy_id"]}
        result = registry.call(name, scopes, **args) if args else {
            "ok": False, "error": "missing id for tool call"}
        tool_outputs[name] = result
        span("tool_call", tool=name, ok=result["ok"],
             error=result.get("error"))

    claim = tool_outputs.get("claim_summary", {}).get("result")
    policy = tool_outputs.get("lookup_policy", {}).get("result")
    premium = tool_outputs.get("premium_summary", {}).get("result")

    parts = []
    citations = []
    if hits:
        citations.append(hits[0]["doc_id"])
        # Cite by title in the prose; the doc id stays in the structured
        # citations list so the validator is not tripped by its digits.
        parts.append(f"Per the {hits[0]['title'].lower()}: "
                     f"{hits[0]['text']}")
    if claim:
        parts.append(f"Claim {claim['claim_id']} ({claim['product']}) was "
                     f"{claim['status']} for ${claim['amount']:.2f} after "
                     f"{claim['duration_days']} days.")
    if policy:
        parts.append(f"Policy {policy['policy_id']} covers "
                     f"{policy['lives_covered']} lives at "
                     f"${policy['premium_monthly']:.2f} per month.")
    if premium:
        parts.append(f"Premiums collected total "
                     f"${premium['total_premium']:.2f} over "
                     f"{premium['months']} months.")
    answer = " ".join(parts) if parts else "No source data found for this question."
    span("compose", citations=citations, chars=len(answer))

    from genai_pipeline.genai import NUMBER_RE, groundedness_check

    facts = {}
    for output in tool_outputs.values():
        result = output.get("result")
        if isinstance(result, dict):
            facts.update(result)
    for hit in hits:
        facts[hit["doc_id"]] = hit["text"]
    check = groundedness_check(answer, facts)
    span("validate", grounded=check["grounded"],
         unsupported=check["unsupported_numbers"])

    amount = claim["amount"] if claim else 0.0
    needs_approval = bool(claim) and amount >= APPROVAL_THRESHOLD
    status = "awaiting_approval" if needs_approval else "complete"
    if needs_approval:
        span("approval_gate", reason=f"amount ${amount:.2f} at or above "
             f"${APPROVAL_THRESHOLD:.2f} threshold", status="paused")
    span("done", status=status,
         total_ms=round((time.perf_counter() - started) * 1000, 2))

    return {"question": question, "answer": answer,
            "citations": citations, "grounded": check["grounded"],
            "unsupported_numbers": check["unsupported_numbers"],
            "status": status, "needs_approval": needs_approval,
            "amount": amount, "trace": trace,
            "audit_log": registry.audit_log}


def resolve_approval(run, approved, reviewer="human-reviewer"):
    """Resolve a paused run. Returns the run with its final status."""
    if run["status"] != "awaiting_approval":
        raise ValueError("run is not awaiting approval")
    run["status"] = "approved" if approved else "rejected"
    run["approval"] = {"approved": approved, "reviewer": reviewer}
    run["trace"].append({"step": "approval_resolved",
                         "approved": approved, "reviewer": reviewer})
    return run


# ---------------------------------------------------------------------------
# Event-driven runs: a claim-filed event triggers an agent run.
# ---------------------------------------------------------------------------

class EventQueue:
    """In-memory event queue; claim_filed events trigger agent runs."""

    def __init__(self):
        self.events = []
        self.handled = []

    def emit(self, event_type, payload):
        self.events.append({"type": event_type, "payload": payload})

    def drain(self, handler):
        while self.events:
            event = self.events.pop(0)
            self.handled.append(handler(event))


def handle_claim_filed(event, claims, policies, premiums):
    """Handler: run the agent on the filed claim and return its run."""
    claim_id = event["payload"]["claim_id"]
    return run_agent(f"What is the status of claim {claim_id}?",
                     claims, policies, premiums)


# ---------------------------------------------------------------------------
# Evaluation / observability: seeded eval set, aggregate quality metrics.
# ---------------------------------------------------------------------------

EVAL_CASES = [
    {"question": "What is the status of claim C0001?",
     "claim_id": "C0001"},
    {"question": "What is the elimination period for short-term disability?",
     "claim_id": None},
    {"question": "How much premium was collected for policy P0002?",
     "claim_id": None},
]


def evaluate_agent(claims, policies, premiums):
    """Run the seeded eval set; report groundedness, citations, routing."""
    runs = []
    for case in EVAL_CASES:
        question = case["question"]
        if case["claim_id"]:
            runs.append(run_agent(question, claims, policies, premiums))
        else:
            runs.append(run_agent(question, claims, policies, premiums))
    grounded = sum(1 for r in runs if r["grounded"]) / len(runs)
    cited = sum(1 for r in runs if r["citations"]) / len(runs)
    tool_ok = sum(1 for r in runs
                  for step in r["trace"]
                  if step["step"] == "tool_call" and step["ok"])
    tool_total = sum(1 for r in runs for step in r["trace"]
                     if step["step"] == "tool_call")
    high_value = [r for r in runs if r["amount"] >= APPROVAL_THRESHOLD]
    routing_ok = all(r["status"] == "awaiting_approval" for r in high_value)
    latencies = [step["ms"] for r in runs for step in r["trace"]
                 if step["step"] == "done"]
    return {"cases": len(runs), "groundedness_rate": round(grounded, 3),
            "citation_coverage": round(cited, 3),
            "tool_success_rate": round(tool_ok / tool_total, 3)
            if tool_total else 0.0,
            "approval_routing_correct": routing_ok,
            "max_run_ms": round(max(latencies), 2) if latencies else 0.0}
