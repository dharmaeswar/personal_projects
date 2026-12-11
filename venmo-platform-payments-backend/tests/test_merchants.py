"""Merchant onboarding, business profiles, commerce discovery and
the checkout gate (added Dec 11, 2026 for PayPal R0139261)."""
import pytest

from venmo.api import Api
from venmo.merchants import MerchantService


def _apply(svc, **over):
    body = dict(legal_name="Blue Bottle Coffee LLC",
                business_email="ops@bluebottle.example",
                category="food_and_drink", tax_id_last4="4821",
                payout_token="payout_synth_001",
                display_name="Blue Bottle Coffee",
                description="Coffee shops and beans")
    body.update(over)
    return svc.apply(**body)


def _approved(svc, **over):
    merchant = _apply(svc, **over)
    svc.start_review(merchant.merchant_id)
    return svc.decide(merchant.merchant_id, approve=True)


def test_onboarding_happy_path_approves_for_checkout():
    svc = MerchantService()
    merchant = _approved(svc)
    assert merchant.status == "approved"
    gate = svc.checkout_eligibility(merchant.merchant_id)
    assert gate == {"merchant_id": merchant.merchant_id,
                    "eligible": True, "reasons": []}
    assert merchant.public_profile()["accepts_checkout"] is True


def test_checkout_blocked_until_approved_with_reasons():
    svc = MerchantService()
    merchant = _apply(svc)
    gate = svc.checkout_eligibility(merchant.merchant_id)
    assert gate["eligible"] is False
    assert "not been reviewed" in gate["reasons"][0]
    svc.start_review(merchant.merchant_id)
    gate = svc.checkout_eligibility(merchant.merchant_id)
    assert "under review" in gate["reasons"][0]


def test_rejection_needs_reason_and_blocks_checkout():
    svc = MerchantService()
    merchant = _apply(svc)
    svc.start_review(merchant.merchant_id)
    with pytest.raises(ValueError, match="rejection reason"):
        svc.decide(merchant.merchant_id, approve=False)
    svc.decide(merchant.merchant_id, approve=False,
               reason="identity could not be verified")
    gate = svc.checkout_eligibility(merchant.merchant_id)
    assert gate["eligible"] is False
    assert "identity could not be verified" in gate["reasons"][0]


def test_decide_requires_review_first():
    svc = MerchantService()
    merchant = _apply(svc)
    with pytest.raises(ValueError, match="start review first"):
        svc.decide(merchant.merchant_id, approve=True)


def test_apply_validation():
    svc = MerchantService()
    with pytest.raises(ValueError, match="business_email"):
        _apply(svc, business_email="not-an-email")
    with pytest.raises(ValueError, match="category"):
        _apply(svc, category="gambling")
    with pytest.raises(ValueError, match="tax_id_last4"):
        _apply(svc, tax_id_last4="12")
    with pytest.raises(ValueError, match="payout_token"):
        _apply(svc, payout_token="bank-account-123")


def test_apply_is_idempotent_and_email_unique_while_live():
    svc = MerchantService()
    first = _apply(svc, idempotency_key="apply-1")
    retry = _apply(svc, idempotency_key="apply-1")
    assert retry.merchant_id == first.merchant_id
    with pytest.raises(ValueError, match="already exists"):
        _apply(svc, idempotency_key="apply-2")


def test_rejected_merchant_may_reapply():
    svc = MerchantService()
    merchant = _apply(svc)
    svc.start_review(merchant.merchant_id)
    svc.decide(merchant.merchant_id, approve=False, reason="missing docs")
    again = _apply(svc)
    assert again.merchant_id != merchant.merchant_id
    assert again.status == "applied"


def test_profile_update_never_exposes_tax_or_payout():
    svc = MerchantService()
    merchant = _approved(svc)
    svc.update_profile(merchant.merchant_id,
                       description="Now with cold brew",
                       website="https://bluebottle.example")
    profile = merchant.public_profile()
    assert profile["description"] == "Now with cold brew"
    assert "tax_id_last4" not in profile
    assert "payout_token" not in profile
    with pytest.raises(ValueError, match="website"):
        svc.update_profile(merchant.merchant_id, website="ftp://x.example")


def test_discovery_only_approved_ranked_and_filtered():
    svc = MerchantService()
    _approved(svc)
    _approved(svc, legal_name="Blue Bottle Roasters LLC",
              business_email="hi@roasters.example",
              display_name="Blue Bottle Roasters",
              description="Wholesale beans")
    _apply(svc, legal_name="Pending Coffee LLC",
           business_email="p@pending.example",
           display_name="Pending Coffee", description="Coffee pending")
    hits = svc.discover(query="coffee")
    names = [h["display_name"] for h in hits]
    assert names == ["Blue Bottle Coffee"]  # pending never appears
    hits = svc.discover(query="blue bottle")
    assert [h["display_name"] for h in hits] == [
        "Blue Bottle Coffee", "Blue Bottle Roasters"]
    assert svc.discover(category="travel") == []
    with pytest.raises(ValueError, match="category"):
        svc.discover(category="gambling")


def test_api_merchant_routes_end_to_end():
    api = Api()
    status, body = api.handle("POST", "/v1/merchants", {
        "legal_name": "Blue Bottle Coffee LLC",
        "business_email": "ops@bluebottle.example",
        "category": "food_and_drink", "tax_id_last4": "4821",
        "payout_token": "payout_synth_001",
        "display_name": "Blue Bottle Coffee",
        "idempotency_key": "apply-1"})
    assert status == 201 and body["status"] == "applied"
    merchant_id = body["merchant_id"]
    status, gate = api.handle(
        "GET", f"/v1/merchants/{merchant_id}/checkout-eligibility")
    assert status == 200 and gate["eligible"] is False
    api.handle("POST", f"/v1/merchants/{merchant_id}/review", {})
    status, body = api.handle(
        "POST", f"/v1/merchants/{merchant_id}/decide", {"approve": True})
    assert status == 200 and body["accepts_checkout"] is True
    status, body = api.handle("POST", "/v1/discovery/search",
                              {"query": "blue", "category": "food_and_drink"})
    assert status == 200
    assert [m["display_name"] for m in body["merchants"]] == [
        "Blue Bottle Coffee"]
    status, body = api.handle("POST", "/v1/merchants", {
        "legal_name": "Bad Co", "business_email": "nope",
        "category": "retail", "tax_id_last4": "0001",
        "payout_token": "payout_x"})
    assert status == 400
