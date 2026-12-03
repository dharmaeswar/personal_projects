"""End-to-end tests: the full guardrail pipeline over the tool surface."""

from trading_guardrails.scopes import Token
from trading_guardrails.tools import TradingGuardrailsService

ACCOUNTS = {"A1": {"cash": 250_000.0, "positions": {"AAPL": 120}}}
PRICES = {"AAPL": 200.0, "MSFT": 400.0}

FULL = ["trade:place", "trade:cancel", "trade:read", "account:read",
        "trade:approve"]


def make_service():
    return TradingGuardrailsService(ACCOUNTS, PRICES)


def agent(scopes=None):
    return Token("A1", "agent-1", scopes or FULL)


def test_small_order_executes_end_to_end():
    s = make_service()
    result = s.call("place_order", agent(), {
        "symbol": "AAPL", "side": "BUY", "qty": 10, "limit_price": 200.0,
        "idempotency_key": "k-1"})
    assert result["ok"] is True
    assert result["status"] == "FILLED"
    assert result["fill_price"] == 200.0
    assert s.brokerage.cash("A1") == 248_000.0
    assert s.metrics["executed"] == 1


def test_same_idempotency_key_replays_without_second_fill():
    s = make_service()
    args = {"symbol": "AAPL", "side": "BUY", "qty": 10,
            "limit_price": 200.0, "idempotency_key": "k-1"}
    first = s.call("place_order", agent(), args)
    second = s.call("place_order", agent(), args)
    assert second["replay"] is True
    assert second["order_id"] == first["order_id"]
    assert s.brokerage.cash("A1") == 248_000.0
    assert s.metrics["replays"] == 1
    assert s.metrics["executed"] == 1


def test_missing_scope_never_touches_brokerage():
    s = make_service()
    read_only = Token("A1", "agent-ro", ["trade:read"])
    result = s.call("place_order", read_only, {
        "symbol": "AAPL", "side": "BUY", "qty": 1, "limit_price": 200.0,
        "idempotency_key": "k-1"})
    assert result["ok"] is False
    assert result["missing_scopes"] == ["trade:place"]
    assert s.brokerage.orders == []
    assert len(s.audit.decisions("DENIED")) == 1


def test_large_order_is_held_then_executes_after_approval():
    s = make_service()
    held = s.call("place_order", agent(), {
        "symbol": "MSFT", "side": "BUY", "qty": 100, "limit_price": 400.0,
        "idempotency_key": "k-1"})
    assert held["ok"] is False and held["held"] is True
    assert "approval_request_id" in held
    assert s.brokerage.orders == []
    approved = s.call("approve_trade", agent(), {
        "approval_request_id": held["approval_request_id"]})
    assert approved["ok"] is True
    assert approved["status"] == "FILLED"
    assert s.brokerage.cash("A1") == 210_000.0


def test_duplicate_order_is_held_for_approval():
    s = make_service()
    args = {"symbol": "AAPL", "side": "BUY", "qty": 10,
            "limit_price": 200.0, "idempotency_key": "k-1"}
    assert s.call("place_order", agent(), args)["ok"] is True
    second = s.call("place_order", agent(), dict(args, idempotency_key="k-2"))
    assert second["held"] is True
    assert "duplicate" in second["reason"]
    assert s.metrics["executed"] == 1


def test_order_over_per_order_cap_is_denied():
    s = make_service()
    result = s.call("place_order", agent(), {
        "symbol": "MSFT", "side": "BUY", "qty": 200, "limit_price": 400.0,
        "idempotency_key": "k-1"})
    assert result["ok"] is False
    assert result["error"] == "limit breached"
    assert "per-order cap" in result["reason"]
    assert s.brokerage.orders == []


def test_rate_limit_blocks_after_capacity():
    s = TradingGuardrailsService(ACCOUNTS, PRICES, rate_capacity=2,
                                  rate_refill=0.0)
    token = agent(["trade:read"])
    assert s.call("get_quote", token, {"symbol": "AAPL"})["ok"] is True
    assert s.call("get_quote", token, {"symbol": "AAPL"})["ok"] is True
    blocked = s.call("get_quote", token, {"symbol": "AAPL"})
    assert blocked["ok"] is False
    assert blocked["error"] == "rate limit exceeded"


def test_unknown_tool_and_unknown_symbol():
    s = make_service()
    assert s.call("nope", agent(), {})["error"].startswith("unknown tool")
    result = s.call("get_quote", agent(), {"symbol": "NOPE"})
    assert result == {"ok": False, "error": "unknown symbol"}


def test_get_positions_returns_cash_and_positions():
    s = make_service()
    result = s.call("get_positions", agent(), {})
    assert result == {"ok": True, "cash": 250_000.0,
                      "positions": {"AAPL": 120}}


def test_list_tools_declares_scopes():
    s = make_service()
    tools = {t["name"]: t for t in s.list_tools()}
    assert tools["place_order"]["required_scopes"] == ["trade:place"]
    assert tools["approve_trade"]["required_scopes"] == ["trade:approve"]
    assert len(tools) == 5


def test_audit_trail_covers_every_decision():
    s = make_service()
    s.call("place_order", agent(), {
        "symbol": "AAPL", "side": "BUY", "qty": 10, "limit_price": 200.0,
        "idempotency_key": "k-1"})
    s.call("place_order", Token("A1", "agent-ro", ["trade:read"]), {
        "symbol": "AAPL", "side": "BUY", "qty": 1, "limit_price": 200.0,
        "idempotency_key": "k-2"})
    decisions = [e.decision for e in s.audit.entries]
    assert decisions == ["EXECUTED", "DENIED"]
    assert s.metrics["calls"] == 2
