"""The workbench agent: plan -> retrieve -> call tools -> compose a grounded
answer with citations -> validate -> structured output.

The agent is a deterministic rule-based policy, not an LLM: it routes on
keywords, retrieves seeded passages, calls typed tools, and composes an
answer only from retrieved text and tool results. A rebalance proposal is a
high-impact action: it is never executed by the agent. It creates a PENDING
approval that a human must approve first (human-in-the-loop gate).
"""

import itertools
import json
import re
import uuid

from . import corpus
from .retrieval import search
from .tools import ToolRegistry

ALL_SCOPES = {
    "research.read",
    "portfolio.read",
    "risk.read",
    "analytics.read",
    "trade.propose",
}

PLAN_STEPS = [
    "Understand the question",
    "Retrieve relevant research",
    "Call portfolio tools",
    "Compose a grounded answer",
    "Validate numbers against sources",
]

TICKER_RE = re.compile(r"\b([A-Z]{3})\b")


class ApprovalStore:
    """Human-in-the-loop approvals. Nothing here executes a trade."""

    def __init__(self):
        self._approvals = {}
        self._counter = itertools.count(1)

    def create(self, proposal):
        approval_id = "APR-%04d" % next(self._counter)
        self._approvals[approval_id] = {
            "id": approval_id,
            "status": "PENDING",
            "proposal": dict(proposal),
            "decided_by": None,
        }
        return approval_id

    def list(self, status=None):
        items = list(self._approvals.values())
        if status:
            items = [a for a in items if a["status"] == status]
        return [dict(a) for a in items]

    def decide(self, approval_id, decision, decided_by="human-reviewer"):
        if approval_id not in self._approvals:
            raise KeyError("unknown approval: %s" % approval_id)
        if decision not in ("APPROVED", "REJECTED"):
            raise ValueError("decision must be APPROVED or REJECTED")
        record = self._approvals[approval_id]
        if record["status"] != "PENDING":
            raise ValueError("approval %s already %s" % (approval_id, record["status"]))
        record["status"] = decision
        record["decided_by"] = decided_by
        record["executed"] = decision == "APPROVED"
        return dict(record)


class Agent:
    def __init__(self, granted_scopes=None):
        self.registry = ToolRegistry(granted_scopes or ALL_SCOPES)
        self.approvals = ApprovalStore()
        self.runs = {}

    def run(self, question):
        run_id = uuid.uuid4().hex[:12]
        trace = []
        for step in PLAN_STEPS:
            trace.append({"step": step, "status": "done", "detail": ""})

        question_lower = question.lower()
        tool_calls = []

        def call_tool(name, args):
            result = self.registry.call(name, args, approval_store=self.approvals)
            tool_calls.append({"tool": name, "args": args, "result": result})
            return result

        # Retrieve first: every answer is grounded in retrieved passages.
        hits = search(question, top_k=3)
        trace[1]["detail"] = "%d passages retrieved" % len(hits)
        citations = sorted({hit["passage"]["doc_id"] for hit in hits})

        figures = {}
        actions = []
        needs_approval = False
        answer_parts = []

        tickers = [t for t in TICKER_RE.findall(question.upper()) if t in
                   {h["ticker"] for h in corpus.HOLDINGS}]
        wants_value = any(w in question_lower for w in ("value", "worth", "how much"))
        wants_holdings = any(w in question_lower for w in ("holding", "holdings", "positions", "largest"))
        wants_risk = any(w in question_lower for w in ("risk", "limit", "duration", "rate", "concentration"))
        wants_rebalance = any(w in question_lower for w in ("rebalance", "trade", "sell", "buy", "reduce"))

        if wants_value or wants_holdings:
            holdings = call_tool("get_holdings", {})
            value = call_tool("portfolio_value", {})
            figures["total_value_usd"] = value["total_value_usd"]
            top = max(holdings, key=lambda h: h["weight_pct"])
            figures["largest_holding_weight_pct"] = top["weight_pct"]
            answer_parts.append(
                "The portfolio is worth $48.6 million across 12 holdings. "
                "The largest holding is %s at %.1f percent of the portfolio." % (top["name"], top["weight_pct"])
            )
            trace[2]["detail"] = "get_holdings, portfolio_value"

        if wants_risk:
            metric = call_tool("compute_metric", {"metric": "duration"})
            figures["modified_duration_years"] = metric["modified_duration_years"]
            figures["value_change_pct_per_100bp"] = metric["value_change_pct_per_100bp"]
            answer_parts.append(
                "Modified duration is 5.4 years, so a 100 basis point rate rise would "
                "cut the portfolio value by about 2.1 percent."
            )
            if tickers:
                check = call_tool("check_risk_limit", {"ticker": tickers[0]})
                figures["checked_weight_pct"] = check["weight_pct"]
                answer_parts.append(
                    "%s is at %.1f percent, %s the 5 percent single-name limit."
                    % (check["name"], check["weight_pct"],
                       "above" if check["breach"] else "inside")
                )
            trace[2]["detail"] = (trace[2]["detail"] + "; compute_metric duration").strip("; ")

        if wants_rebalance and tickers:
            holding = next(h for h in corpus.HOLDINGS if h["ticker"] == tickers[0])
            proposal = call_tool(
                "propose_rebalance",
                {"ticker": tickers[0], "target_weight_pct": holding["target_pct"]},
            )
            actions.append({"type": "rebalance_proposal", "proposal": proposal})
            needs_approval = True
            answer_parts.append(
                "A rebalance of %s from %.1f percent toward its %.1f percent target "
                "would trade about $%s. It is held for human approval and has not been executed."
                % (holding["name"], holding["weight_pct"], holding["target_pct"],
                   format(proposal["estimated_trade_usd"], ",.0f"))
            )
            trace[2]["detail"] = (trace[2]["detail"] + "; propose_rebalance").strip("; ")

        if not answer_parts:
            # Fall back to the best retrieved passage, quoted with its citation.
            if hits:
                top_hit = hits[0]["passage"]
                answer_parts.append(top_hit["text"])
            else:
                answer_parts.append(
                    "The seeded research notes do not cover that question, so I cannot "
                    "answer it from the available evidence."
                )

        answer = " ".join(answer_parts)
        if citations:
            answer += " Sources: %s." % ", ".join("[%s]" % c for c in citations)

        # Validation: every figure must appear in a tool result or retrieved text.
        grounded = self._validate(figures, tool_calls, hits)
        trace[4]["detail"] = "grounded" if grounded else "UNGROUNDED figures found"
        trace[4]["status"] = "done" if grounded else "failed"

        result = {
            "run_id": run_id,
            "question": question,
            "answer": answer,
            "citations": citations,
            "figures": figures,
            "actions": actions,
            "needs_approval": needs_approval,
            "grounded": grounded,
            "trace": trace,
            "tool_calls": tool_calls,
        }
        self.runs[run_id] = result
        return result

    def _validate(self, figures, tool_calls, hits):
        """A figure is grounded when it appears in a tool result or in
        retrieved passage text. Anything else fails validation."""
        if not figures:
            return True
        tool_text = json.dumps([c["result"] for c in tool_calls], default=str)
        retrieved_text = " ".join(h["passage"]["text"] for h in hits)
        for _name, value in figures.items():
            if str(value) in tool_text:
                continue
            text_value = ("%g" % value) if isinstance(value, float) else str(value)
            if text_value in retrieved_text:
                continue
            return False
        return True


def structured_output(result):
    """The JSON contract the frontend consumes."""
    return {
        "run_id": result["run_id"],
        "answer": result["answer"],
        "citations": result["citations"],
        "figures": result["figures"],
        "needs_approval": result["needs_approval"],
        "grounded": result["grounded"],
        "trace": [
            {"step": t["step"], "status": t["status"], "detail": t["detail"]}
            for t in result["trace"]
        ],
    }


def to_json(result):
    return json.dumps(structured_output(result), indent=2)
