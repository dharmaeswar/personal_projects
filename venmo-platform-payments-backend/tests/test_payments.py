import pytest
from decimal import Decimal

from venmo.payments import PaymentService


@pytest.fixture
def svc():
    service = PaymentService()
    alice = service.identities.register("Alice", "alice@example.com", "+17165550101")
    bob = service.identities.register("Bob", "bob@example.com", "+17165550102")
    service.ledger.fund(alice.user_id, "1000.00", "topup-alice")
    service.ledger.fund(bob.user_id, "50.00", "topup-bob")
    return service, alice.user_id, bob.user_id


def test_send_happy_path(svc):
    service, alice, bob = svc
    payment = service.send(alice, bob, "120.00", note="dinner", idempotency_key="k-1")
    assert payment.status == "completed"
    assert service.balance(alice) == Decimal("880.00")
    assert service.balance(bob) == Decimal("170.00")
    assert service.ledger.check_invariant() is True


def test_send_is_idempotent(svc):
    service, alice, bob = svc
    first = service.send(alice, bob, "40.00", idempotency_key="k-dup")
    second = service.send(alice, bob, "40.00", idempotency_key="k-dup")
    assert first.payment_id == second.payment_id
    assert service.balance(alice) == Decimal("960.00")  # moved once, not twice
    assert service.balance(bob) == Decimal("90.00")


def test_send_rejects_insufficient_funds(svc):
    service, alice, bob = svc
    service.identities.verify(alice, ["drivers_license", "ssn_last4"])
    with pytest.raises(ValueError, match="insufficient funds"):
        service.send(alice, bob, "1000.01", idempotency_key="k-2")
    assert service.balance(alice) == Decimal("1000.00")


def test_send_enforces_unverified_daily_limit(svc):
    service, alice, bob = svc
    with pytest.raises(ValueError, match="daily limit"):
        service.send(alice, bob, "300.00", idempotency_key="k-3")


def test_send_enforces_monthly_limit_after_verification(svc):
    service, alice, bob = svc
    service.identities.verify(alice, ["drivers_license", "ssn_last4"])  # VERIFIED: 60000/mo
    service.ledger.fund(alice, "100000.00", "topup-alice-2")
    # Seed $55,000 of this month's sends directly on the ledger, backdated
    # two days so they count toward the monthly window but not today's
    # daily window. A $6,000 send then stays inside the $10,000 daily
    # limit but breaches the $60,000 monthly limit.
    # NOTE (Dec 1, 2026 fix): the monthly window is the calendar month,
    # so "two days ago" leaves the month on the 1st/2nd and the test
    # failed on those days. Freeze "now" to a mid-month date so the
    # backdate always lands inside the same calendar month.
    from datetime import datetime, timedelta, timezone
    from unittest import mock
    frozen_now = datetime(2026, 11, 15, 12, 0, tzinfo=timezone.utc)
    with mock.patch("venmo.payments.datetime") as mock_dt:
        mock_dt.now.return_value = frozen_now
        service.ledger.transfer(alice, bob, "55000.00", "seed-month-volume")
        backdated = (frozen_now - timedelta(days=2)).replace(
            hour=0, minute=0, second=0, microsecond=0).isoformat()
        for entry in service.ledger.entries:
            if entry.reference == "seed-month-volume":
                entry.created_at = backdated
        with pytest.raises(ValueError, match="monthly limit"):
            service.send(alice, bob, "6000.00", idempotency_key="k-5")


def test_send_blocks_blocked_payee(svc):
    service, alice, _bob = svc
    with pytest.raises(ValueError, match="blocked by compliance"):
        service.send(alice, "usr_blocked_001", "10.00", idempotency_key="k-6")


def test_large_payment_flagged_for_review(svc):
    service, alice, bob = svc
    service.identities.verify(alice, ["drivers_license", "ssn_last4"])
    service.ledger.fund(alice, "5000.00", "topup-alice-3")
    payment = service.send(alice, bob, "5000.00", idempotency_key="k-7")
    assert payment.review is True


def test_request_approve_and_decline(svc):
    service, alice, bob = svc
    req = service.request_money(bob, alice, "25.00", note="coffee")
    assert req.status == "pending"
    payment = service.approve_request(req.request_id, idempotency_key="k-8")
    assert payment.sender == alice and payment.recipient == bob
    assert req.status == "paid"
    req2 = service.request_money(bob, alice, "5.00")
    service.decline_request(req2.request_id)
    assert req2.status == "declined"
    with pytest.raises(ValueError, match="already declined"):
        service.approve_request(req2.request_id)


def test_refund_restores_balances(svc):
    service, alice, bob = svc
    payment = service.send(alice, bob, "60.00", idempotency_key="k-9")
    refunded = service.refund(payment.payment_id)
    assert refunded.status == "refunded"
    assert service.balance(alice) == Decimal("1000.00")
    assert service.balance(bob) == Decimal("50.00")
    with pytest.raises(ValueError, match="cannot refund"):
        service.refund(payment.payment_id)


def test_payment_events_published(svc):
    service, alice, bob = svc
    service.send(alice, bob, "10.00", idempotency_key="k-10")
    assert service.bus.topic_size("payment.created") == 1
    assert service.bus.topic_size("payment.completed") == 1
    assert service.compliance.verify_chain() is True
