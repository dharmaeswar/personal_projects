import pytest
from website_platform.checkout import CheckoutService, CheckoutError, risk_decision


def make(svc=None, **kw):
    svc = svc or CheckoutService()
    args = dict(amount_cents=2500, currency="USD", merchant_id="m1",
                customer_id="c1", idempotency_key="k1")
    args.update(kw)
    return svc, svc.create_intent(**args)


def test_low_risk_checkout_succeeds():
    svc, intent = make()
    done = svc.confirm(intent["id"], payment_token="tok_visa", last4="4242")
    assert done["status"] == "succeeded" and done["risk"]["decision"] == "allow"


def test_confirm_is_idempotent():
    svc, intent = make()
    a = svc.confirm(intent["id"], payment_token="tok_visa", last4="4242")
    b = svc.confirm(intent["id"], payment_token="tok_other", last4="9999")
    assert a is b and b["payment"]["last4"] == "4242"


def test_create_replays_same_idempotency_key():
    svc, first = make()
    _, second = make(svc)
    assert first["id"] == second["id"]


def test_high_risk_is_blocked_with_reasons():
    svc, intent = make(amount_cents=900_000, attempts_last_hour=6,
                       billing_country="US", ip_country="GB")
    done = svc.confirm(intent["id"], payment_token="tok_x", last4="4242")
    assert done["status"] == "blocked" and done["risk"]["reasons"]


def test_medium_risk_goes_to_review():
    svc, intent = make(amount_cents=600_000)
    assert svc.confirm(intent["id"], payment_token="tok_x", last4="4242")["status"] == "in_review"


@pytest.mark.parametrize("kw", [dict(amount_cents=0), dict(amount_cents=25.5),
                                dict(currency="JPY"), dict(merchant_id="")])
def test_invalid_intents_rejected(kw):
    with pytest.raises(CheckoutError):
        make(**kw)


def test_raw_card_number_never_accepted():
    svc, intent = make()
    with pytest.raises(CheckoutError):
        svc.confirm(intent["id"], payment_token="4242424242424242", last4="4242")


def test_risk_decision_bands():
    assert risk_decision(100)["decision"] == "allow"
    assert risk_decision(600_000)["decision"] == "review"
    assert risk_decision(600_000, attempts_last_hour=9)["decision"] == "deny"
