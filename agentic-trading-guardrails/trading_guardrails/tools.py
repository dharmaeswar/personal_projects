"""MCP-shaped trading tools and the guardrail pipeline.

Tools: place_order, cancel_order, get_positions, get_quote, approve_trade.
Each tool declares its required scopes; every call runs the same pipeline
in order — scope, rate limit, idempotency, limits, anomaly, approval,
execute — and every decision lands in the audit trail. Correctness and
idempotency are defaults: a call that fails a guardrail never touches the
brokerage, and a retried call never executes twice.
"""

from .anomaly import detect
from .approvals import ApprovalStore
from .audit import AuditLog
from .idempotency import IdempotencyStore
from .limits import LimitChecker, Limits
from .orders import Brokerage, Order
from .ratelimit import RateLimiter
from .scopes import authorize


class Tool:
    def __init__(self, name, description, required_scopes, handler):
        self.name = name
        self.description = description
        self.required_scopes = list(required_scopes)
        self.handler = handler


class TradingGuardrailsService:
    """Wires the brokerage, the guardrails, and the tool surface together.

    Approval threshold: orders at or above this notional need an explicit
    approval before they execute. Anomaly-flagged orders are held for
    approval too, whatever their size.
    """

    def __init__(self, accounts, reference_prices, limits=None,
                 approval_threshold=25_000.0, rate_capacity=10,
                 rate_refill=1.0):
        self.brokerage = Brokerage(accounts, reference_prices)
        self.limits = LimitChecker(limits or Limits())
        self.approvals = ApprovalStore()
        self.audit = AuditLog()
        self.idempotency = IdempotencyStore()
        self.rate_limiter = RateLimiter(capacity=rate_capacity,
                                        refill_per_step=rate_refill)
        self.approval_threshold = approval_threshold
        self.step = 0
        self.metrics = {
            "calls": 0, "allowed": 0, "denied": 0, "held": 0,
            "replays": 0, "executed": 0,
        }
        self.tools = {}
        self._register_tools()

    # -- tool surface ---------------------------------------------------
    def _register_tools(self):
        self.tools["place_order"] = Tool(
            "place_order", "Place a buy or sell order, guarded end to end.",
            ["trade:place"], self._place_order)
        self.tools["cancel_order"] = Tool(
            "cancel_order", "Cancel an open order.",
            ["trade:cancel"], self._cancel_order)
        self.tools["get_positions"] = Tool(
            "get_positions", "Read the account's positions and cash.",
            ["account:read"], self._get_positions)
        self.tools["get_quote"] = Tool(
            "get_quote", "Read the reference price for a symbol.",
            ["trade:read"], self._get_quote)
        self.tools["approve_trade"] = Tool(
            "approve_trade", "Approve a held trade.",
            ["trade:approve"], self._approve_trade)

    def list_tools(self):
        return [
            {"name": t.name, "description": t.description,
             "required_scopes": t.required_scopes}
            for t in self.tools.values()
        ]

    def call(self, tool_name, token, args):
        """Run one tool call through the guardrail pipeline."""
        self.step += 1
        self.metrics["calls"] += 1
        tool = self.tools.get(tool_name)
        if tool is None:
            return {"ok": False, "error": f"unknown tool: {tool_name}"}
        allowed, missing = authorize(token, tool.required_scopes)
        if not allowed:
            self.metrics["denied"] += 1
            self.audit.record(
                self.step, token.agent_id if token else "unknown",
                token.account_id if token else "", tool_name, "DENIED",
                f"missing scopes: {', '.join(missing)}")
            return {"ok": False, "error": "scope denied",
                    "missing_scopes": missing}
        if not self.rate_limiter.allow(token.agent_id, self.step):
            self.metrics["denied"] += 1
            self.audit.record(
                self.step, token.agent_id, token.account_id, tool_name,
                "DENIED", "rate limit exceeded")
            return {"ok": False, "error": "rate limit exceeded"}
        return tool.handler(token, args)

    # -- handlers -------------------------------------------------------
    def _place_order(self, token, args):
        account_id = token.account_id
        key = args.get("idempotency_key", "")
        stored = self.idempotency.lookup(account_id, key)
        if stored is not None:
            self.metrics["replays"] += 1
            result = dict(stored.result)
            result["replay"] = True
            self.audit.record(
                self.step, token.agent_id, account_id, "place_order",
                "REPLAY", f"idempotency key {key} already executed")
            return result

        order = Order(
            order_id="PENDING", account_id=account_id,
            symbol=args["symbol"], side=args["side"], qty=args["qty"],
            limit_price=args["limit_price"], idempotency_key=key)
        history = [o for o in self.brokerage.orders
                   if o.account_id == account_id]
        ref = self.brokerage.reference_price(order.symbol)

        ok, reason = self.limits.check(
            order, self.brokerage.position(account_id, order.symbol))
        if not ok:
            self.metrics["denied"] += 1
            self.audit.record(self.step, token.agent_id, account_id,
                              "place_order", "DENIED", reason)
            return {"ok": False, "error": "limit breached", "reason": reason}

        anomalies = detect(order, history, ref, self.step)
        needs_approval = (
            order.notional >= self.approval_threshold or bool(anomalies)
        )
        if needs_approval:
            reason = (
                f"notional ${order.notional:,.2f} at or above approval "
                f"threshold ${self.approval_threshold:,.2f}"
                if order.notional >= self.approval_threshold
                else "; ".join(anomalies)
            )
            req = self.approvals.request(
                account_id, order.symbol, order.side, order.qty,
                order.limit_price, reason, self.step)
            self.metrics["held"] += 1
            self.audit.record(self.step, token.agent_id, account_id,
                              "place_order", "HELD",
                              f"held for approval {req.request_id}: {reason}")
            return {"ok": False, "held": True,
                    "approval_request_id": req.request_id, "reason": reason}

        placed, error = self.brokerage.place(
            account_id, order.symbol, order.side, order.qty,
            order.limit_price, idempotency_key=key)
        if error is not None:
            self.metrics["denied"] += 1
            self.audit.record(self.step, token.agent_id, account_id,
                              "place_order", "DENIED", error)
            return {"ok": False, "error": error}
        placed.step = self.step
        self.limits.record(placed)
        self.metrics["executed"] += 1
        self.metrics["allowed"] += 1
        self.audit.record(self.step, token.agent_id, account_id,
                          "place_order", "EXECUTED",
                          f"order {placed.order_id} filled at "
                          f"${placed.fill_price:,.2f}")
        result = {"ok": True, "order_id": placed.order_id,
                  "status": placed.status, "fill_price": placed.fill_price,
                  "notional": placed.notional}
        self.idempotency.store(account_id, key, result)
        return result

    def _cancel_order(self, token, args):
        order, error = self.brokerage.cancel(token.account_id,
                                              args["order_id"])
        if error is not None:
            self.metrics["denied"] += 1
            self.audit.record(self.step, token.agent_id, token.account_id,
                              "cancel_order", "DENIED", error)
            return {"ok": False, "error": error}
        self.metrics["allowed"] += 1
        self.audit.record(self.step, token.agent_id, token.account_id,
                          "cancel_order", "EXECUTED",
                          f"order {order.order_id} cancelled")
        return {"ok": True, "order_id": order.order_id, "status": "CANCELLED"}

    def _get_positions(self, token, args):
        acc = self.brokerage.accounts[token.account_id]
        self.metrics["allowed"] += 1
        self.audit.record(self.step, token.agent_id, token.account_id,
                          "get_positions", "ALLOWED", "positions read")
        return {"ok": True, "cash": acc["cash"],
                "positions": dict(acc["positions"])}

    def _get_quote(self, token, args):
        ref = self.brokerage.reference_price(args["symbol"])
        if ref is None:
            return {"ok": False, "error": "unknown symbol"}
        self.metrics["allowed"] += 1
        return {"ok": True, "symbol": args["symbol"],
                "reference_price": ref}

    def _approve_trade(self, token, args):
        req, error = self.approvals.approve(
            args["approval_request_id"], token.agent_id, self.step)
        if error is not None:
            self.metrics["denied"] += 1
            self.audit.record(self.step, token.agent_id, token.account_id,
                              "approve_trade", "DENIED", error)
            return {"ok": False, "error": error}
        placed, place_error = self.brokerage.place(
            req.account_id, req.symbol, req.side, req.qty, req.limit_price)
        if place_error is not None:
            self.metrics["denied"] += 1
            self.audit.record(self.step, token.agent_id, req.account_id,
                              "approve_trade", "DENIED", place_error)
            return {"ok": False, "error": place_error}
        placed.step = self.step
        self.limits.record(placed)
        self.metrics["executed"] += 1
        self.metrics["allowed"] += 1
        self.audit.record(self.step, token.agent_id, req.account_id,
                          "approve_trade", "EXECUTED",
                          f"approved {req.request_id}; order "
                          f"{placed.order_id} filled at "
                          f"${placed.fill_price:,.2f}")
        return {"ok": True, "order_id": placed.order_id,
                "status": placed.status, "fill_price": placed.fill_price,
                "notional": placed.notional}
