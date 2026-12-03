import json

from trading_guardrails.audit import AuditLog
from trading_guardrails.idempotency import IdempotencyStore
from trading_guardrails.ratelimit import RateLimiter


def test_audit_records_and_filters():
    log = AuditLog()
    log.record(1, "agent-1", "A1", "place_order", "EXECUTED", "filled")
    log.record(2, "agent-1", "A1", "place_order", "DENIED", "limit")
    log.record(3, "agent-2", "A2", "get_positions", "ALLOWED", "read")
    assert len(log.for_account("A1")) == 2
    assert len(log.decisions("DENIED")) == 1
    lines = log.to_jsonl().splitlines()
    assert len(lines) == 3
    assert json.loads(lines[0])["decision"] == "EXECUTED"


def test_idempotency_store_round_trips_and_scopes_to_account():
    store = IdempotencyStore()
    assert store.lookup("A1", "k-1") is None
    store.store("A1", "k-1", {"ok": True, "order_id": "ORD-000001"})
    found = store.lookup("A1", "k-1")
    assert found.result["order_id"] == "ORD-000001"
    assert store.lookup("A2", "k-1") is None
    assert store.lookup("A1", "") is None


def test_rate_limiter_allows_up_to_capacity_then_blocks():
    limiter = RateLimiter(capacity=3, refill_per_step=0.0)
    assert [limiter.allow("agent-1", step=1) for _ in range(3)] == [True] * 3
    assert limiter.allow("agent-1", step=1) is False
    assert limiter.allow("agent-2", step=1) is True


def test_rate_limiter_refills_one_token_per_step():
    limiter = RateLimiter(capacity=2, refill_per_step=1.0)
    assert limiter.allow("agent-1", step=1)
    assert limiter.allow("agent-1", step=1)
    assert limiter.allow("agent-1", step=1) is False
    assert limiter.allow("agent-1", step=2) is True
    assert limiter.allow("agent-1", step=2) is False
    assert limiter.allow("agent-1", step=4) is True
