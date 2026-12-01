"""Tests for API auth / rate limiting (venmo/auth.py) and product
analytics (venmo/analytics.py)."""
from decimal import Decimal

from venmo.analytics import (payment_outcomes, payment_volume_by_day,
                             product_summary, request_funnel, review_flag_rate,
                             top_senders)
from venmo.api import Api
from venmo.auth import ApiKeyAuth
from venmo.payments import PaymentService


def make_service():
    svc = PaymentService()
    alice = svc.identities.register("Alice", "alice@example.com", "+17165550101")
    bob = svc.identities.register("Bob", "bob@example.com", "+17165550102")
    svc.identities.verify(alice.user_id, ["drivers_license", "ssn_last4"])
    svc.ledger.fund(alice.user_id, "1000.00", "test-topup")
    svc.ledger.fund(bob.user_id, "50.00", "test-topup")
    return svc, alice.user_id, bob.user_id


def make_authed_api(limit=100):
    auth = ApiKeyAuth()
    read_key = auth.issue_key("read-only", {"read"}, limit=limit)
    write_key = auth.issue_key("full", {"read", "write"}, limit=limit)
    api = Api(auth=auth)
    return api, auth, read_key, write_key


def headers(key):
    return {"Authorization": f"Bearer {key.key}"}


# --- auth ---

def test_health_stays_public_with_auth_on():
    api, _auth, _r, _w = make_authed_api()
    assert api.handle("GET", "/health") == (200, {"status": "ok"})


def test_missing_key_is_401():
    api, _auth, _r, _w = make_authed_api()
    status, body = api.handle("GET", "/v1/users/nope/balance")
    assert status == 401
    assert "error" in body


def test_unknown_key_is_401():
    api, _auth, _r, _w = make_authed_api()
    status, _body = api.handle("GET", "/v1/users/nope/balance",
                               headers={"Authorization": "Bearer deadbeef"})
    assert status == 401


def test_read_key_can_read_but_not_write():
    api, _auth, read_key, _w = make_authed_api()
    # Seed data through an unauthenticated api on the same service.
    api2 = Api(service=api.service)
    _s, alice = api2.handle("POST", "/v1/users", {
        "display_name": "Alice", "email": "alice@example.com",
        "phone": "+17165550101"})
    status, _body = api.handle("GET", f"/v1/users/{alice['user_id']}/balance",
                               headers=headers(read_key))
    assert status == 200
    status, body = api.handle("POST", "/v1/users", {
        "display_name": "Eve", "email": "eve@example.com",
        "phone": "+17165550103"}, headers=headers(read_key))
    assert status == 403
    assert "read" in body["error"] or "write" in body["error"]


def test_write_key_can_write():
    api, _auth, _r, write_key = make_authed_api()
    status, user = api.handle("POST", "/v1/users", {
        "display_name": "Alice", "email": "alice@example.com",
        "phone": "+17165550101"}, headers=headers(write_key))
    assert status == 201
    assert user["display_name"] == "Alice"


def test_rate_limit_returns_429_with_retry_hint():
    clock = [1000.0]

    def fake_clock():
        return clock[0]

    auth = ApiKeyAuth(clock=fake_clock)
    key = auth.issue_key("tight", {"read", "write"}, limit=2, window_seconds=60.0)
    api = Api(auth=auth)
    h = headers(key)
    assert api.handle("GET", "/health", headers=h)[0] == 200  # public, no token spent
    assert api.handle("GET", "/v1/users/x/balance", headers=h)[0] == 200
    assert api.handle("GET", "/v1/users/x/balance", headers=h)[0] == 200
    status, body = api.handle("GET", "/v1/users/x/balance", headers=h)
    assert status == 429
    assert body["retry_after_seconds"] > 0
    # After the window passes the bucket refills.
    clock[0] += 61.0
    assert api.handle("GET", "/v1/users/x/balance", headers=h)[0] == 200


def test_revoked_key_is_401():
    api, auth, _r, write_key = make_authed_api()
    assert auth.revoke_key(write_key.key) is True
    status, _body = api.handle("POST", "/v1/users", {
        "display_name": "Alice", "email": "alice@example.com",
        "phone": "+17165550101"}, headers=headers(write_key))
    assert status == 401


# --- analytics ---

def test_volume_by_day_and_outcomes():
    svc, alice, bob = make_service()
    svc.send(alice, bob, "120.00", note="tickets", idempotency_key="a-1")
    svc.send(alice, bob, "30.00", note="lunch", idempotency_key="a-2")
    req = svc.request_money(bob, alice, "25.00", note="coffee")
    p = svc.approve_request(req.request_id, idempotency_key="a-3")
    svc.refund(p.payment_id)

    volume = payment_volume_by_day(svc)
    assert len(volume) == 1
    assert volume[0]["payments"] == 2
    assert Decimal(volume[0]["gross_volume"]) == Decimal("150.00")

    outcomes = payment_outcomes(svc)
    assert outcomes["total_payments"] == 3
    assert outcomes["by_status"] == {"completed": 2, "refunded": 1}
    assert outcomes["refund_rate"] == round(1 / 3, 4)


def test_request_funnel_and_top_senders():
    svc, alice, bob = make_service()
    svc.send(alice, bob, "120.00", idempotency_key="b-1")
    req1 = svc.request_money(bob, alice, "25.00")
    svc.approve_request(req1.request_id, idempotency_key="b-2")
    svc.request_money(bob, alice, "10.00")  # stays pending
    req3 = svc.request_money(alice, bob, "5.00")
    svc.decline_request(req3.request_id)

    funnel = request_funnel(svc)
    assert funnel["total_requests"] == 3
    assert funnel["by_status"] == {"declined": 1, "paid": 1, "pending": 1}
    assert funnel["conversion_rate"] == round(1 / 3, 4)

    senders = top_senders(svc)
    assert senders[0]["user_id"] == alice
    assert Decimal(senders[0]["gross_volume"]) == Decimal("145.00")


def test_analytics_empty_service():
    svc = PaymentService()
    assert payment_volume_by_day(svc) == []
    assert payment_outcomes(svc)["total_payments"] == 0
    assert request_funnel(svc)["conversion_rate"] == 0.0
    assert top_senders(svc) == []
    assert review_flag_rate(svc)["flag_rate"] == 0.0


def test_product_summary_combines_sections():
    svc, alice, bob = make_service()
    svc.send(alice, bob, "50.00", idempotency_key="c-1")
    summary = product_summary(svc)
    assert set(summary) == {"volume_by_day", "outcomes", "request_funnel",
                            "top_senders", "review_flags"}
    assert summary["outcomes"]["total_payments"] == 1
