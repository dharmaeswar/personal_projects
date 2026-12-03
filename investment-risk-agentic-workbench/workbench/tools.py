"""MCP-style tool registry: typed tools with JSON-Schema-style contracts,
scope-based authorisation (deny by default) and an audit log.

Tools run over seeded data only. No network, no live prices, no real trades.
`propose_rebalance` never executes a trade: it creates an approval request
that a human must approve first (see agent.ApprovalStore).
"""

from . import corpus


class ToolError(Exception):
    pass


def _check_args(tool, args):
    schema = tool["schema"]
    for name in schema.get("required", []):
        if name not in args:
            raise ToolError("missing required argument: %s" % name)
    for name, spec in schema.get("properties", {}).items():
        if name not in args:
            continue
        value = args[name]
        expected = spec.get("type")
        if expected == "string" and not isinstance(value, str):
            raise ToolError("argument %s must be a string" % name)
        if expected == "number" and not isinstance(value, (int, float)):
            raise ToolError("argument %s must be a number" % name)
        if expected == "integer" and not isinstance(value, int):
            raise ToolError("argument %s must be an integer" % name)
        if "enum" in spec and value not in spec["enum"]:
            raise ToolError("argument %s must be one of %s" % (name, spec["enum"]))


class ToolRegistry:
    def __init__(self, granted_scopes):
        self.granted_scopes = set(granted_scopes)
        self.audit_log = []
        self.tools = {
            "search_research": {
                "description": "Search the seeded research, risk and policy documents.",
                "scope": "research.read",
                "schema": {
                    "type": "object",
                    "properties": {
                        "query": {"type": "string"},
                        "top_k": {"type": "integer"},
                    },
                    "required": ["query"],
                },
                "handler": self._search_research,
            },
            "get_holdings": {
                "description": "List the seeded portfolio holdings with weights and targets.",
                "scope": "portfolio.read",
                "schema": {"type": "object", "properties": {}, "required": []},
                "handler": self._get_holdings,
            },
            "portfolio_value": {
                "description": "Return the seeded total portfolio value in dollars.",
                "scope": "portfolio.read",
                "schema": {"type": "object", "properties": {}, "required": []},
                "handler": self._portfolio_value,
            },
            "check_risk_limit": {
                "description": "Check one holding against the 5 percent single-name limit.",
                "scope": "risk.read",
                "schema": {
                    "type": "object",
                    "properties": {"ticker": {"type": "string"}},
                    "required": ["ticker"],
                },
                "handler": self._check_risk_limit,
            },
            "compute_metric": {
                "description": "Compute a seeded portfolio metric: duration, weighted yield, concentration.",
                "scope": "analytics.read",
                "schema": {
                    "type": "object",
                    "properties": {
                        "metric": {
                            "type": "string",
                            "enum": ["duration", "weighted_yield", "concentration"],
                        },
                    },
                    "required": ["metric"],
                },
                "handler": self._compute_metric,
            },
            "propose_rebalance": {
                "description": "Propose a rebalance trade. Creates an approval request; never trades.",
                "scope": "trade.propose",
                "schema": {
                    "type": "object",
                    "properties": {
                        "ticker": {"type": "string"},
                        "target_weight_pct": {"type": "number"},
                    },
                    "required": ["ticker", "target_weight_pct"],
                },
                "handler": self._propose_rebalance,
            },
        }

    def list_tools(self):
        return [
            {"name": name, "description": spec["description"], "scope": spec["scope"]}
            for name, spec in self.tools.items()
        ]

    def call(self, name, args, approval_store=None):
        if name not in self.tools:
            raise ToolError("unknown tool: %s" % name)
        tool = self.tools[name]
        if tool["scope"] not in self.granted_scopes:
            self.audit_log.append(
                {"tool": name, "args": args, "status": "denied", "scope": tool["scope"]}
            )
            raise ToolError("scope denied: %s needs %s" % (name, tool["scope"]))
        _check_args(tool, args)
        result = tool["handler"](args, approval_store)
        self.audit_log.append(
            {"tool": name, "args": args, "status": "ok", "scope": tool["scope"]}
        )
        return result

    # -- handlers ---------------------------------------------------------
    def _search_research(self, args, _store):
        from .retrieval import search

        hits = search(args["query"], top_k=args.get("top_k", 3))
        return [
            {
                "doc_id": hit["passage"]["doc_id"],
                "title": hit["passage"]["title"],
                "score": hit["score"],
                "text": hit["passage"]["text"],
            }
            for hit in hits
        ]

    def _get_holdings(self, _args, _store):
        return [dict(h) for h in corpus.HOLDINGS]

    def _portfolio_value(self, _args, _store):
        return {"total_value_usd": corpus.PORTFOLIO_VALUE_USD}

    def _check_risk_limit(self, args, _store):
        ticker = args["ticker"].upper()
        for holding in corpus.HOLDINGS:
            if holding["ticker"] == ticker:
                over = holding["weight_pct"] > corpus.SINGLE_NAME_LIMIT_PCT
                return {
                    "ticker": ticker,
                    "name": holding["name"],
                    "weight_pct": holding["weight_pct"],
                    "limit_pct": corpus.SINGLE_NAME_LIMIT_PCT,
                    "breach": over,
                    "verdict": "BREACH" if over else "WITHIN LIMIT",
                }
        raise ToolError("unknown ticker: %s" % ticker)

    def _compute_metric(self, args, _store):
        metric = args["metric"]
        if metric == "duration":
            return {
                "metric": "duration",
                "modified_duration_years": corpus.MODIFIED_DURATION_YEARS,
                "value_change_pct_per_100bp": -2.1,
            }
        if metric == "weighted_yield":
            return {
                "metric": "weighted_yield",
                "weighted_avg_yield_pct": corpus.WEIGHTED_AVG_YIELD_PCT,
            }
        if metric == "concentration":
            top = max(corpus.HOLDINGS, key=lambda h: h["weight_pct"])
            return {
                "metric": "concentration",
                "largest_holding": top["name"],
                "largest_weight_pct": top["weight_pct"],
                "limit_pct": corpus.SINGLE_NAME_LIMIT_PCT,
            }
        raise ToolError("unknown metric: %s" % metric)

    def _propose_rebalance(self, args, approval_store):
        ticker = args["ticker"].upper()
        holding = next((h for h in corpus.HOLDINGS if h["ticker"] == ticker), None)
        if holding is None:
            raise ToolError("unknown ticker: %s" % ticker)
        drift = holding["weight_pct"] - holding["target_pct"]
        trade_value = abs(drift) / 100.0 * corpus.PORTFOLIO_VALUE_USD
        proposal = {
            "ticker": ticker,
            "name": holding["name"],
            "current_weight_pct": holding["weight_pct"],
            "target_weight_pct": args["target_weight_pct"],
            "drift_pp": round(drift, 2),
            "estimated_trade_usd": round(trade_value, 2),
            "needs_approval": trade_value > corpus.APPROVAL_THRESHOLD_USD,
        }
        if approval_store is not None:
            proposal["approval_id"] = approval_store.create(proposal)
        return proposal
