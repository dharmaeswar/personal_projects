from decimal import Decimal

from venmo.compliance import Compliance
from venmo.observability import Observability


def test_screen_blocks_blocked_payee():
    result = Compliance().screen("alice", "usr_blocked_001", Decimal("10.00"))
    assert result.allowed is False
    assert "blocked list" in result.reasons[0]


def test_screen_flags_large_amount_for_review():
    result = Compliance().screen("alice", "bob", Decimal("5000.00"))
    assert result.allowed is True
    assert result.review is True


def test_screen_enforces_velocity_limit():
    comp = Compliance()
    for _ in range(20):
        assert comp.screen("alice", "bob", Decimal("1.00"), now=1000.0).allowed
    blocked = comp.screen("alice", "bob", Decimal("1.00"), now=1001.0)
    assert blocked.allowed is False
    assert "velocity limit" in blocked.reasons[0]
    # Another sender is unaffected.
    assert comp.screen("carol", "bob", Decimal("1.00"), now=1002.0).allowed


def test_audit_chain_verifies():
    comp = Compliance()
    comp.record("payment.completed", {"payment_id": "pay_000001"})
    comp.record("payment.refunded", {"payment_id": "pay_000001"})
    assert comp.verify_chain() is True


def test_audit_chain_detects_tampering():
    comp = Compliance()
    comp.record("payment.completed", {"payment_id": "pay_000001"})
    comp.audit[0].detail["payment_id"] = "pay_999999"
    assert comp.verify_chain() is False


def test_observability_counters_and_latency():
    obs = Observability()
    obs.count("payments.completed", 3)
    obs.observe("payments.send_ms", 12.0)
    obs.observe("payments.send_ms", 8.0)
    summary = obs.summary()
    assert summary["counters"]["payments.completed"] == 3
    assert summary["latencies"]["payments.send_ms"]["count"] == 2
    assert summary["latencies"]["payments.send_ms"]["mean_ms"] == 10.0
    assert summary["latencies"]["payments.send_ms"]["max_ms"] == 12.0
