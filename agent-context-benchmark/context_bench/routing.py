"""Agent routing: choose RAG, SQL tool, MCP tool, or direct answer.

Production LLM agents (Equinix-style AI platform work) must route each
request before spending model/tool budget: knowledge questions go to RAG
retrieval, numeric/aggregate questions go to a SQL tool, action requests
go to an MCP-style tool call, and everything else is answered directly
or refused as out of scope. This module is a deterministic, offline
stand-in for a learned router / embedding classifier: weighted keyword
signals per route, a confidence score, a low-confidence fallback to
RAG (safe: grounded retrieval), and an evaluation harness reporting
accuracy and per-route precision/recall on labelled cases. No LLM,
embedding model, or external service is called.
"""
from dataclasses import dataclass

ROUTES = ("rag", "sql_tool", "mcp_tool", "direct")

_SIGNALS = {
    "sql_tool": ("how many", "count", "total", "average", "sum", "revenue",
                 "per month", "by region", "trend", "metric", "rows"),
    "mcp_tool": ("create ticket", "open ticket", "restart", "deploy",
                 "schedule", "send email", "update record", "provision",
                 "book", "cancel"),
    "rag": ("what is", "explain", "policy", "document", "guide", "how does",
            "procedure", "definition", "according to", "summarize"),
    "direct": ("hello", "thanks", "who are you", "joke"),
}
# Tie-break / fallback order: grounded retrieval beats guessing.
_PRIORITY = ("mcp_tool", "sql_tool", "rag", "direct")


@dataclass(frozen=True)
class RouteDecision:
    route: str
    confidence: float
    scores: dict
    tool_call: dict | None  # MCP-style {tool, arguments} when routed to a tool
    fallback: bool


def route(query: str, threshold: float = 0.34) -> RouteDecision:
    q = f" {query.lower().strip()} "
    scores = {r: sum(1 for s in sigs if s in q) for r, sigs in _SIGNALS.items()}
    total = sum(scores.values())
    if total == 0:
        return RouteDecision("rag", 0.0, scores, None, True)
    best = max(_PRIORITY, key=lambda r: (scores[r], -_PRIORITY.index(r)))
    confidence = scores[best] / total
    if confidence < threshold:
        return RouteDecision("rag", confidence, scores, None, True)
    tool_call = None
    if best == "sql_tool":
        tool_call = {"tool": "run_query", "arguments": {"question": query}}
    elif best == "mcp_tool":
        tool_call = {"tool": "execute_action", "arguments": {"request": query}}
    elif best == "rag":
        tool_call = {"tool": "search_knowledge_base", "arguments": {"query": query}}
    return RouteDecision(best, confidence, scores, tool_call, False)


def evaluate_routing(cases):
    """cases: list of (query, expected_route). Returns accuracy + per-route P/R."""
    confusion = {r: {p: 0 for p in ROUTES} for r in ROUTES}
    fallbacks = 0
    for query, expected in cases:
        d = route(query)
        confusion[expected][d.route] += 1
        fallbacks += int(d.fallback)
    n = len(cases)
    correct = sum(confusion[r][r] for r in ROUTES)
    per_route = {}
    for r in ROUTES:
        tp = confusion[r][r]
        predicted = sum(confusion[e][r] for e in ROUTES)
        actual = sum(confusion[r].values())
        per_route[r] = {
            "precision": tp / predicted if predicted else 0.0,
            "recall": tp / actual if actual else 0.0,
        }
    return {"n": n, "accuracy": correct / n if n else 0.0,
            "fallbacks": fallbacks, "confusion": confusion,
            "per_route": per_route}


DEMO_CASES = [
    ("What is the policy for data center access?", "rag"),
    ("Explain the procedure according to the guide", "rag"),
    ("How many tickets per month by region?", "sql_tool"),
    ("Total revenue trend by region", "sql_tool"),
    ("Create ticket and schedule a restart", "mcp_tool"),
    ("Deploy and provision the service", "mcp_tool"),
    ("Hello, thanks", "direct"),
    ("Summarize the document definition", "rag"),
]
