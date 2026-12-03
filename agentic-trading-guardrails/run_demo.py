"""Demo: run a guarded trading session and print what happened."""

import json

from trading_guardrails.scopes import Token
from trading_guardrails.tools import TradingGuardrailsService


def main():
    with open("data/accounts.json") as f:
        seed = json.load(f)
    service = TradingGuardrailsService(seed["accounts"],
                                       seed["reference_prices"])
    agent = Token("ACCT-001", "agent-7",
                  ["trade:place", "trade:cancel", "trade:read",
                   "account:read"])
    approver = Token("ACCT-001", "human-desk",
                     ["trade:approve", "trade:read", "account:read"])
    read_only = Token("ACCT-001", "agent-readonly", ["trade:read"])

    print("1. Small buy, fully guarded:")
    print("  ", service.call("place_order", agent, {
        "symbol": "AAPL", "side": "BUY", "qty": 10,
        "limit_price": 232.50, "idempotency_key": "k-001"}))
    print("2. Same idempotency key again (must replay, not re-execute):")
    print("  ", service.call("place_order", agent, {
        "symbol": "AAPL", "side": "BUY", "qty": 10,
        "limit_price": 232.50, "idempotency_key": "k-001"}))
    print("3. Read-only agent tries to trade (must be scope-denied):")
    print("  ", service.call("place_order", read_only, {
        "symbol": "AAPL", "side": "BUY", "qty": 1,
        "limit_price": 232.50, "idempotency_key": "k-002"}))
    print("4. Large buy, $47,091 notional (must be held for approval):")
    held = service.call("place_order", agent, {
        "symbol": "MSFT", "side": "BUY", "qty": 110,
        "limit_price": 428.10, "idempotency_key": "k-003"})
    print("  ", held)
    print("5. Approver approves the held trade:")
    print("  ", service.call("approve_trade", approver, {
        "approval_request_id": held["approval_request_id"]}))
    print("6. Duplicate of the first order (same symbol/side/qty/price):")
    print("  ", service.call("place_order", agent, {
        "symbol": "AAPL", "side": "BUY", "qty": 10,
        "limit_price": 232.50, "idempotency_key": "k-004"}))
    print("7. Positions after the session:")
    print("  ", service.call("get_positions", agent, {}))
    print("Metrics:", service.metrics)
    print("Audit entries:", len(service.audit.entries),
          "| denied:", len(service.audit.decisions("DENIED")),
          "| held:", len(service.audit.decisions("HELD")),
          "| executed:", len(service.audit.decisions("EXECUTED")))


if __name__ == "__main__":
    main()
