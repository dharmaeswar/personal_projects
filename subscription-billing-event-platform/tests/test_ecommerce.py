import json, pytest
from subscription_billing.ecommerce import EcommerceService

@pytest.fixture
def svc():
    s = EcommerceService(); s.add_product("p1", "Card pack", 500, 10); s.add_product("p2", "Box", 2000, 2); return s

def test_server_priced_order_and_stock(svc):
    o = svc.create_order("o1", "buyer-1", [("p1", 2), ("p2", 1)])
    assert o["total_cents"] == 3000
    assert svc.handle("GET", "/v1/products")[1]["products"][0]["stock"] == 8

def test_order_idempotent_and_oversell_rejected(svc):
    svc.create_order("o1", "b", [("p2", 2)])
    assert svc.create_order("o1", "b", [("p2", 2)])["total_cents"] == 4000
    with pytest.raises(ValueError): svc.create_order("o2", "b", [("p2", 1)])

def test_rest_dispatcher(svc):
    assert svc.handle("POST", "/v1/subscriptions", {"id":"s1","buyer":"b","plan":"monthly"})[0] == 201
    assert svc.handle("GET", "/nope")[0] == 404
    assert svc.handle("POST", "/v1/orders", {"id":"o9","buyer":"b","items":[["missing",1]]})[0] == 400

def test_signed_webhook_renew_cancel_and_replay(svc):
    svc.subscribe("s1", "b", "monthly")
    for eid, kind in [("e1","subscription.renewed"), ("e2","subscription.cancelled")]:
        payload = {"subscription_id": "s1"}
        sig = svc.sign(json.dumps(payload, sort_keys=True).encode())
        assert svc.handle_webhook(eid, kind, payload, sig)["status"] == "processed"
        assert svc.handle_webhook(eid, kind, payload, sig)["status"] == "duplicate_ignored"
    row = svc.db.execute("SELECT status, renewals FROM subscriptions WHERE id='s1'").fetchone()
    assert (row[0], row[1]) == ("CANCELLED", 1)

def test_bad_signature_rejected(svc):
    with pytest.raises(ValueError):
        svc.handle_webhook("e9", "subscription.renewed", {"subscription_id":"s1"}, "bad")
