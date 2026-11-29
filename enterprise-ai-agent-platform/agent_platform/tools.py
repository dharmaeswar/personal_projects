"""Tool registry and deterministic tool implementations.

Tools are the only way an agent touches enterprise systems. Every call is
checked against the caller's scopes (deny by default) and written to an
audit log. The tools here are deterministic stand-ins with seeded data so
the platform runs offline: a real deployment swaps each handler for a live
connector without changing the registry or the agents.
"""
from __future__ import annotations

from .models import Tool


class ToolError(ValueError):
    pass


class AuthorizationError(PermissionError):
    pass


# Seeded enterprise data: holdings and policy documents. Synthetic only.
HOLDINGS = {
    "ACME": {"shares": 12000, "price": 84.50, "sector": "Technology"},
    "GLOBEX": {"shares": 8000, "price": 132.25, "sector": "Energy"},
    "INITECH": {"shares": 25000, "price": 41.10, "sector": "Financials"},
}

DOCUMENTS = [
    ("DOC-001", "Investment policy", "The portfolio limits any single holding to 5 percent of net assets. "
     "Rebalancing is reviewed quarterly by the investment committee."),
    ("DOC-002", "Risk limits", "Value at risk is capped at 2 percent of net assets on a one-day 95 percent "
     "basis. Stress tests run monthly against a 2008-style drawdown scenario."),
    ("DOC-003", "ESG guidelines", "Thermal coal producers are excluded. Portfolio carbon intensity must "
     "fall 7 percent year on year."),
    ("DOC-004", "Trading procedures", "Orders above 10000 shares need pre-trade approval from the desk head. "
     "All trades settle T+1."),
]


def _search_documents(query: str, **_: object) -> str:
    words = {w.lower() for w in query.split() if len(w) > 2}
    hits = [f"{doc_id} [{title}]: {text}" for doc_id, title, text in DOCUMENTS
            if words & {w.lower() for w in text.split()}]
    return "\n".join(hits) if hits else "No matching documents."

def _query_holdings(ticker: str, **_: object) -> str:
    holding = HOLDINGS.get(ticker.upper())
    if holding is None:
        return f"No holding for ticker {ticker.upper()}."
    value = holding["shares"] * holding["price"]
    return (f"{ticker.upper()}: {holding['shares']} shares @ ${holding['price']:.2f} "
            f"= ${value:,.2f} ({holding['sector']})")

def _portfolio_value(**_: object) -> str:
    total = sum(h["shares"] * h["price"] for h in HOLDINGS.values())
    lines = [f"Total portfolio value: ${total:,.2f}"]
    for ticker, h in sorted(HOLDINGS.items()):
        lines.append(f"  {ticker}: ${h['shares'] * h['price']:,.2f} "
                     f"({h['shares'] * h['price'] / total * 100:.1f}%)")
    return "\n".join(lines)

def _check_limit(ticker: str, **_: object) -> str:
    holding = HOLDINGS.get(ticker.upper())
    if holding is None:
        return f"No holding for ticker {ticker.upper()}."
    total = sum(h["shares"] * h["price"] for h in HOLDINGS.values())
    weight = holding["shares"] * holding["price"] / total * 100
    status = "WITHIN LIMIT" if weight <= 5.0 else "BREACH: exceeds 5% single-holding limit"
    return f"{ticker.upper()} weight {weight:.2f}% — {status}."


_HANDLERS = {
    "search_documents": _search_documents,
    "query_holdings": _query_holdings,
    "portfolio_value": _portfolio_value,
    "check_limit": _check_limit,
}


class ToolRegistry:
    def __init__(self) -> None:
        self._tools: dict[str, Tool] = {}
        self.audit_log: list[dict[str, str]] = []

    def register(self, tool: Tool) -> Tool:
        if tool.name in self._tools:
            raise ToolError(f"tool {tool.name!r} already registered")
        if tool.name not in _HANDLERS:
            raise ToolError(f"no handler implemented for tool {tool.name!r}")
        self._tools[tool.name] = tool
        return tool

    def register_defaults(self) -> None:
        self.register(Tool("search_documents", "Search enterprise policy documents",
                           ["docs:read"], ["query"]))
        self.register(Tool("query_holdings", "Look up a portfolio holding by ticker",
                           ["holdings:read"], ["ticker"]))
        self.register(Tool("portfolio_value", "Total portfolio value and weights",
                           ["holdings:read"], []))
        self.register(Tool("check_limit", "Check a holding against the 5% single-name limit",
                           ["holdings:read", "limits:read"], ["ticker"]))

    def get(self, name: str) -> Tool:
        try:
            return self._tools[name]
        except KeyError:
            raise ToolError(f"unknown tool {name!r}") from None

    def call(self, name: str, caller_scopes: list[str], **kwargs: object) -> str:
        tool = self.get(name)
        missing = [s for s in tool.required_scopes if s not in caller_scopes]
        allowed = not missing
        self.audit_log.append({
            "tool": name, "scopes": ",".join(caller_scopes),
            "allowed": str(allowed),
            "missing": ",".join(missing),
        })
        if missing:
            raise AuthorizationError(
                f"caller lacks scopes for {name!r}: missing {missing}")
        return str(_HANDLERS[name](**kwargs))
