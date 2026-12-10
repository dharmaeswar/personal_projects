"""Disputes workflow tests (Dec 10, 2026 Affirm update)."""
import pytest

from venmo.api import Api
from venmo.disputes import DisputeService
from venmo.payments import PaymentService


@pytest.fixture()
def svc():
    payments = PaymentService()
    alice = payments.identities.register("Alice", "alice@example.com",
                                         "+14155550101")
    bob = payments.identities.register("Bob", "bob@example.com",
                                        "+14155550102")
    payments.ledger.fund(alice.user_id, "500.00", "seed")
    payment = payments.send(alice.user_id, bob.user_id, "120.00",
                            note="order 42", idempotency_key="k1")
    return payments, DisputeService(payments), alice, bob, payment


def test_open_and_customer_status(svc):
    _, disputes, alice, _, payment = svc
    d = disputes.open_dispute(payment.payment_id, alice.user_id,
                              "item_not_received", "never arrived")
    view = disputes.customer_status(d.dispute_id)
    assert view["status"] == "open"
    assert view["amount"] == "120.00"
    assert view["can_add_evidence"] is True
    assert view["headline"]


def test_open_is_idempotent(svc):
    _, disputes, alice, _, payment = svc
    a = disputes.open_dispute(payment.payment_id, alice.user_id,
                              "duplicate_charge", idempotency_key="d1")
    b = disputes.open_dispute(payment.payment_id, alice.user_id,
                              "duplicate_charge", idempotency_key="d1")
    assert a.dispute_id == b.dispute_id


def test_second_open_dispute_refused(svc):
    _, disputes, alice, _, payment = svc
    disputes.open_dispute(payment.payment_id, alice.user_id, "unauthorized")
    with pytest.raises(ValueError, match="already has open dispute"):
        disputes.open_dispute(payment.payment_id, alice.user_id,
                              "unauthorized")


def test_only_payer_can_open(svc):
    _, disputes, _, bob, payment = svc
    with pytest.raises(ValueError, match="only the payer"):
        disputes.open_dispute(payment.payment_id, bob.user_id, "unauthorized")


def test_unknown_reason_refused(svc):
    _, disputes, alice, _, payment = svc
    with pytest.raises(ValueError, match="unknown dispute reason"):
        disputes.open_dispute(payment.payment_id, alice.user_id, "vibes")


def test_resolve_refund_moves_money_once(svc):
    payments, disputes, alice, bob, payment = svc
    before = payments.balance(alice.user_id)
    d = disputes.open_dispute(payment.payment_id, alice.user_id,
                              "refund_not_received")
    disputes.add_evidence(d.dispute_id, alice.user_id, "tracking shows return")
    disputes.start_review(d.dispute_id)
    disputes.resolve(d.dispute_id, "refund")
    assert payments.payments[payment.payment_id].status == "refunded"
    assert payments.balance(alice.user_id) == before + payment.amount
    with pytest.raises(ValueError, match="already closed"):
        disputes.resolve(d.dispute_id, "refund")


def test_resolve_denied_moves_no_money(svc):
    payments, disputes, alice, bob, payment = svc
    before = payments.balance(bob.user_id)
    d = disputes.open_dispute(payment.payment_id, alice.user_id,
                              "item_not_as_described")
    disputes.resolve(d.dispute_id, "denied")
    assert payments.balance(bob.user_id) == before
    assert disputes.customer_status(d.dispute_id)["can_add_evidence"] is False


def test_withdraw_and_evidence_closed(svc):
    _, disputes, alice, _, payment = svc
    d = disputes.open_dispute(payment.payment_id, alice.user_id, "unauthorized")
    disputes.withdraw(d.dispute_id, alice.user_id)
    with pytest.raises(ValueError, match="evidence is closed"):
        disputes.add_evidence(d.dispute_id, alice.user_id, "late note")


def test_audit_chain_records_dispute(svc):
    payments, disputes, alice, _, payment = svc
    d = disputes.open_dispute(payment.payment_id, alice.user_id, "unauthorized")
    disputes.resolve(d.dispute_id, "denied")
    assert payments.compliance.verify_chain() is True


def test_api_dispute_flow(svc):
    payments, _, alice, _, payment = svc
    api = Api(payments)
    status, body = api.handle(
        "POST", f"/v1/payments/{payment.payment_id}/disputes",
        {"opened_by": alice.user_id, "reason": "item_not_received"})
    assert status == 201
    dispute_id = body["dispute_id"]
    status, body = api.handle("GET", f"/v1/disputes/{dispute_id}")
    assert status == 200 and body["status"] == "open"
    status, body = api.handle("POST", f"/v1/disputes/{dispute_id}/resolve",
                              {"outcome": "refund"})
    assert status == 200 and body["status"] == "resolved_refund"
