"""Refund experience tests: domain logic plus real HTTP round trips."""

import http.client
import json
import threading

import pytest

from payments_api.app import create_server
from payments_api.models import Loan, ValidationError, build_schedule
from payments_api.refunds import RefundStore, validate_refund


def make_loan(principal=12_000, apr_bps=0, term=12):
    return Loan(
        id="loan_test",
        principal_cents=principal,
        apr_bps=apr_bps,
        term_months=term,
        merchant_id="merchant_1",
        customer_id="cust_42",
        schedule=build_schedule(principal, apr_bps, term),
    )


def test_validate_refund_rejects_bad_amounts_and_reasons():
    for payload in (
        {"amount_cents": 0},
        {"amount_cents": -500},
        {"amount_cents": 10.5},
        {"amount_cents": True},
        {"amount_cents": 500, "reason": "changed_mind"},
        {},
    ):
        with pytest.raises(ValidationError):
            validate_refund(payload)
    assert validate_refund({"amount_cents": 500}) == {
        "amount_cents": 500,
        "reason": "other",
    }


def test_partial_refund_reduces_remaining_balance():
    loan = make_loan()
    store = RefundStore()
    refund, created = store.create(
        loan, {"amount_cents": 3_000, "reason": "returned_item"}
    )
    assert created
    assert refund.balance_reduction_cents == 3_000
    assert refund.customer_credit_cents == 0
    assert refund.remaining_balance_cents == 9_000
    assert loan.status == "active"
    assert "$30.00" in refund.explanation
    assert [t["status"] for t in refund.timeline] == ["received", "processed"]


def test_full_refund_after_partial_payment_returns_customer_credit():
    loan = make_loan()
    loan.apply_payment(3_000)
    store = RefundStore()
    refund, _ = store.create(
        loan, {"amount_cents": 12_000, "reason": "merchant_cancelled"}
    )
    assert refund.balance_reduction_cents == 9_000
    assert refund.customer_credit_cents == 3_000
    assert refund.remaining_balance_cents == 0
    assert loan.status == "refunded"
    assert loan.customer_credit_cents == 3_000
    assert "returned to you" in refund.explanation


def test_cumulative_refunds_capped_at_principal():
    loan = make_loan()
    store = RefundStore()
    store.create(loan, {"amount_cents": 10_000, "reason": "other"})
    with pytest.raises(ValidationError, match="refundable amount of 2000"):
        store.create(loan, {"amount_cents": 2_001, "reason": "other"})
    assert loan.refunded_cents == 10_000  # failed attempt moved nothing


def test_idempotent_retry_returns_original_without_double_apply():
    loan = make_loan()
    store = RefundStore()
    first, created = store.create(
        loan, {"amount_cents": 4_000, "reason": "duplicate_charge"},
        idempotency_key="merchant-webhook-1",
    )
    retry, created_again = store.create(
        loan, {"amount_cents": 4_000, "reason": "duplicate_charge"},
        idempotency_key="merchant-webhook-1",
    )
    assert created and not created_again
    assert retry.id == first.id
    assert loan.refunded_cents == 4_000


def test_payment_after_refund_uses_reduced_balance():
    loan = make_loan()
    RefundStore().create(loan, {"amount_cents": 2_000, "reason": "other"})
    with pytest.raises(ValidationError, match="remaining balance of 10000"):
        loan.apply_payment(10_001)
    updated = loan.apply_payment(10_000)
    assert updated["status"] == "paid_off"
    assert updated["remaining_balance_cents"] == 0


def test_refund_summary_for_loan():
    loan = make_loan()
    store = RefundStore()
    store.create(loan, {"amount_cents": 1_500, "reason": "price_adjustment"})
    summary = store.for_loan(loan)
    assert summary["refund_count"] == 1
    assert summary["total_refunded_cents"] == 1_500
    assert summary["refundable_cents"] == 10_500
    assert summary["remaining_balance_cents"] == 10_500
    assert summary["refunds"][0]["reason"] == "price_adjustment"


@pytest.fixture(scope="module")
def server():
    srv = create_server(port=0)
    thread = threading.Thread(target=srv.serve_forever, daemon=True)
    thread.start()
    yield srv
    srv.shutdown()
    srv.server_close()


def _request(server, method, path, body=None, headers=None):
    conn = http.client.HTTPConnection("127.0.0.1", server.server_address[1], timeout=5)
    payload = json.dumps(body) if body is not None else None
    hdrs = {"Content-Type": "application/json"}
    if headers:
        hdrs.update(headers)
    conn.request(method, path, body=payload, headers=hdrs)
    resp = conn.getresponse()
    data = json.loads(resp.read().decode() or "{}")
    conn.close()
    return resp.status, data


def test_refund_http_flow_is_idempotent_and_readable(server):
    status, loan = _request(server, "POST", "/v1/checkout", {
        "principal_cents": 12_000, "apr_bps": 0, "term_months": 12,
        "merchant_id": "merchant_1", "customer_id": "cust_42",
    })
    assert status == 201
    loan_id = loan["id"]

    status, refund = _request(
        server, "POST", f"/v1/loans/{loan_id}/refunds",
        {"amount_cents": 12_000, "reason": "returned_item"},
        headers={"Idempotency-Key": "refund-key-1"},
    )
    assert status == 201
    assert refund["loan_status"] == "refunded"
    assert refund["remaining_balance_cents"] == 0

    status, retry = _request(
        server, "POST", f"/v1/loans/{loan_id}/refunds",
        {"amount_cents": 12_000, "reason": "returned_item"},
        headers={"Idempotency-Key": "refund-key-1"},
    )
    assert status == 200
    assert retry["id"] == refund["id"]

    status, fetched = _request(server, "GET", f"/v1/refunds/{refund['id']}")
    assert status == 200
    assert fetched["explanation"] == refund["explanation"]

    status, summary = _request(server, "GET", f"/v1/loans/{loan_id}/refunds")
    assert status == 200
    assert summary["refund_count"] == 1
    assert summary["refundable_cents"] == 0


def test_refund_http_errors(server):
    status, _ = _request(server, "POST", "/v1/loans/loan_missing/refunds",
                         {"amount_cents": 100, "reason": "other"})
    assert status == 404
    status, loan = _request(server, "POST", "/v1/checkout", {
        "principal_cents": 5_000, "apr_bps": 0, "term_months": 6,
        "merchant_id": "merchant_1", "customer_id": "cust_42",
    })
    assert status == 201
    status, err = _request(server, "POST", f"/v1/loans/{loan['id']}/refunds",
                           {"amount_cents": 5_001, "reason": "other"})
    assert status == 400
    assert "refundable" in err["error"]
    status, _ = _request(server, "GET", "/v1/refunds/refund_missing")
    assert status == 404
