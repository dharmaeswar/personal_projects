"""Contract tests: bad records are quarantined with a named reason."""
from gtm_analytics.contracts import validate_batch, validate_record
from gtm_analytics.seed import OPPORTUNITIES


def test_valid_opportunity_passes():
    assert validate_record("salesforce_opportunity", OPPORTUNITIES[0]) == []


def test_missing_field_rejected():
    bad = {k: v for k, v in OPPORTUNITIES[0].items() if k != "amount_usd"}
    reasons = validate_record("salesforce_opportunity", bad)
    assert any("amount_usd" in r for r in reasons)


def test_unknown_stage_rejected():
    bad = dict(OPPORTUNITIES[0], stage="Dreaming")
    assert any("stage" in r for r in validate_record("salesforce_opportunity", bad))


def test_negative_amount_rejected():
    bad = dict(OPPORTUNITIES[0], amount_usd=-5.0)
    assert any("amount_usd" in r for r in validate_record("salesforce_opportunity", bad))


def test_close_before_created_rejected():
    bad = dict(OPPORTUNITIES[0], created_date="2026-10-15", close_date="2026-08-03")
    assert any("close_date" in r for r in validate_record("salesforce_opportunity", bad))


def test_duplicate_id_quarantined():
    good, quarantined = validate_batch("salesforce_opportunity",
                                       [OPPORTUNITIES[0], OPPORTUNITIES[0]])
    assert len(good) == 1 and len(quarantined) == 1
    assert any("duplicate" in r for _, reasons in quarantined for r in reasons)


def test_bad_email_rejected():
    bad = {"contact_id": "CON-9", "account_id": "ACC-1001", "email": "not-an-email",
           "role": "CTO", "created_date": "2025-01-01"}
    assert any("email" in r for r in validate_record("hubspot_contact", bad))


def test_negative_tokens_rejected():
    bad = {"event_id": "EVT-9", "account_id": "ACC-1001", "event_type": "inference_request",
           "event_date": "2026-11-03", "tokens": -10}
    assert any("tokens" in r for r in validate_record("amplitude_usage_event", bad))


def test_bad_invoice_status_rejected():
    bad = {"invoice_id": "INV-9", "account_id": "ACC-1001", "invoice_date": "2026-11-01",
           "amount_usd": 100.0, "status": "maybe", "period": "2026-11"}
    assert any("status" in r for r in validate_record("billing_invoice", bad))
