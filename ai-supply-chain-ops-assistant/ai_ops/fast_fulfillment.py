"""Fast-fulfillment agent tools (synthetic, deterministic).

Models an AI-native supply-chain workflow: RAG retrieval over seeded
fulfillment runbooks, MCP-style tool registry with scope checks, and
an order-risk scorer. No network or model calls.
"""
from dataclasses import dataclass, field

RUNBOOKS = [
    {"id": "expedite", "text": "expedite order when carrier delay risks sla breach and stock is available at alternate warehouse"},
    {"id": "split", "text": "split shipment when one warehouse lacks full quantity but combined warehouses cover the order"},
    {"id": "hold", "text": "hold order for review when address validation fails or payment risk score is high"},
    {"id": "reroute", "text": "reroute shipment to nearer warehouse to cut transit time and protect delivery promise"},
]

TOOLS = {
    "search_runbooks": {"scope": "read", "desc": "RAG search over fulfillment runbooks"},
    "score_order_risk": {"scope": "read", "desc": "Score SLA risk for an order"},
    "create_task": {"scope": "write", "desc": "Draft a fulfillment task for human approval"},
}
ROLE_SCOPES = {"viewer": {"read"}, "operator": {"read", "write"}}


def search_runbooks(query, top_k=2):
    q = set(query.lower().split())
    scored = []
    for doc in RUNBOOKS:
        overlap = len(q & set(doc["text"].split()))
        if overlap:
            scored.append((overlap, doc))
    scored.sort(key=lambda x: -x[0])
    return [{"id": d["id"], "score": s, "citation": d["text"]} for s, d in scored[:top_k]]


def answer(query):
    hits = search_runbooks(query)
    if not hits:
        return {"answer": "I don't know", "citations": []}
    return {"answer": hits[0]["citation"], "citations": [h["id"] for h in hits]}


def call_tool(role, name, **kwargs):
    if name not in TOOLS:
        return {"ok": False, "error": "unknown tool"}
    if TOOLS[name]["scope"] not in ROLE_SCOPES.get(role, set()):
        return {"ok": False, "error": "scope denied"}
    if name == "search_runbooks":
        return {"ok": True, "result": search_runbooks(kwargs.get("query", ""))}
    if name == "score_order_risk":
        return {"ok": True, "result": score_order_risk(**kwargs)}
    return {"ok": True, "result": {"task": kwargs.get("title", ""), "status": "draft"}}


def score_order_risk(days_to_promise, transit_days, stock_available=True):
    slack = days_to_promise - transit_days
    if not stock_available:
        return {"risk": "high", "reason": "no stock", "slack_days": slack}
    if slack < 0:
        return {"risk": "high", "reason": "transit exceeds promise", "slack_days": slack}
    if slack == 0:
        return {"risk": "medium", "reason": "no slack", "slack_days": slack}
    return {"risk": "low", "reason": "slack available", "slack_days": slack}
