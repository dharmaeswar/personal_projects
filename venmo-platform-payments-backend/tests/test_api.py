from venmo.api import Api


def make_api():
    api = Api()
    status, alice = api.handle("POST", "/v1/users", {
        "display_name": "Alice", "email": "alice@example.com",
        "phone": "+17165550101"})
    assert status == 201
    status, bob = api.handle("POST", "/v1/users", {
        "display_name": "Bob", "email": "bob@example.com",
        "phone": "+17165550102"})
    assert status == 201
    api.handle("POST", f"/v1/users/{alice['user_id']}/fund", {"amount": "500.00"})
    return api, alice["user_id"], bob["user_id"]


def test_health():
    assert Api().handle("GET", "/health") == (200, {"status": "ok"})


def test_register_and_balance_flow():
    api, alice, _bob = make_api()
    assert api.handle("GET", f"/v1/users/{alice}/balance") == (
        200, {"user_id": alice, "balance": "500.00"})


def test_payment_flow_via_api():
    api, alice, bob = make_api()
    status, payment = api.handle("POST", "/v1/payments", {
        "sender": alice, "recipient": bob, "amount": "75.00",
        "note": "rent split", "idempotency_key": "api-k-1"})
    assert status == 201
    assert payment["status"] == "completed"
    assert payment["amount"] == "75.00"
    status, fetched = api.handle("GET", f"/v1/payments/{payment['payment_id']}")
    assert status == 200 and fetched["payment_id"] == payment["payment_id"]
    assert api.handle("GET", f"/v1/users/{bob}/balance")[1]["balance"] == "75.00"


def test_api_rejects_bad_payment():
    api, alice, bob = make_api()
    status, body = api.handle("POST", "/v1/payments", {
        "sender": alice, "recipient": bob, "amount": "9999.00",
        "idempotency_key": "api-k-2"})
    assert status == 400
    assert "error" in body


def test_request_approve_refund_via_api():
    api, alice, bob = make_api()
    status, req = api.handle("POST", "/v1/requests", {
        "requester": bob, "payer": alice, "amount": "30.00", "note": "lunch"})
    assert status == 201
    status, payment = api.handle("POST", f"/v1/requests/{req['request_id']}/approve",
                                 {"idempotency_key": "api-k-3"})
    assert status == 200 and payment["status"] == "completed"
    status, refunded = api.handle("POST", f"/v1/payments/{payment['payment_id']}/refund")
    assert status == 200 and refunded["status"] == "refunded"


def test_unknown_route_returns_404():
    status, body = Api().handle("GET", "/v1/nope")
    assert status == 404
    assert "error" in body
