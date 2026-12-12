from claims_platform.rcm import (
    inventory_aging, lifecycle_summary, payer_scorecard,
    reimbursement_variance, seeded_claims, validate_claims,
    weekly_rcm_report, x12_remittance_summary,
)


def claim(**kw):
    base = {"claim_id": "C1", "payer": "PayerA", "status": "paid",
            "billed": 100.0, "paid": 80.0, "expected_paid": 80.0,
            "denial_reason": None, "service_date": "2026-11-01",
            "submitted_date": "2026-11-05", "adjudicated_date": "2026-11-20"}
    base.update(kw)
    return base


def test_clean_claims_have_no_issues():
    assert validate_claims([claim(), claim(claim_id="C2")]) == []


def test_validation_catches_each_rule():
    rows = [claim(), claim(), claim(claim_id="C3", payer=None),
            claim(claim_id="C4", paid=150.0),
            claim(claim_id="C5", status="denied", paid=0.0),
            claim(claim_id="C6", submitted_date="2026-10-01")]
    rules = {i["rule"] for i in validate_claims(rows)}
    assert rules == {"duplicate_claim_id", "missing_payer", "paid_exceeds_billed",
                     "denied_without_reason", "submitted_before_service"}


def test_lifecycle_collection_rate():
    s = lifecycle_summary([claim(), claim(claim_id="C2", status="denied", paid=0.0,
                                           denial_reason="coding")])
    assert s["paid"]["collection_rate"] == 0.8
    assert s["denied"]["claims"] == 1


def test_payer_scorecard_denial_and_days():
    rows = [claim(), claim(claim_id="C2", status="denied", paid=0.0,
                            denial_reason="missing_auth")]
    card = payer_scorecard(rows)["PayerA"]
    assert card["denial_rate"] == 0.5
    assert card["avg_days_to_adjudicate"] == 15.0
    assert card["top_denial_reason"] == "missing_auth"


def test_inventory_aging_buckets_open_only():
    rows = [claim(status="pending", paid=0.0, adjudicated_date=None),
            claim(claim_id="C2", status="denied", paid=0.0,
                  denial_reason="coding", submitted_date="2026-08-01"),
            claim(claim_id="C3")]  # paid: not inventory
    inv = inventory_aging(rows, "2026-12-12")
    assert inv["open_claims"] == 2
    assert inv["buckets"]["31-60"] == 1 and inv["buckets"]["90+"] == 1


def test_reimbursement_variance_flags_underpaid_only():
    rows = [claim(paid=60.0), claim(claim_id="C2", paid=79.0),
            claim(claim_id="C3", status="pending", paid=0.0)]
    flags = reimbursement_variance(rows)
    assert [f["claim_id"] for f in flags] == ["C1"]
    assert flags[0]["shortfall"] == 20.0


def test_x12_remittance_summary():
    segs = ["CLP*C1*1*100*80~", "CLP*C2*4*100*0~", "CAS*CO*45*20~",
            "CAS*CO*45*5~", "SVC*HC:80053*100~"]
    s = x12_remittance_summary(segs)
    assert s["claims"] == 2 and s["paid_total"] == 80.0
    assert s["adjustment_reasons"] == {"45": 2}


def test_seeded_claims_are_clean_and_complete():
    rows = seeded_claims()
    assert len(rows) == 36 and validate_claims(rows) == []


def test_weekly_report_shape():
    r = weekly_rcm_report(seeded_claims())
    assert set(r) == {"issues", "lifecycle", "payers", "inventory", "underpaid"}
    assert r["inventory"]["open_claims"] > 0
    assert len(r["underpaid"]) > 0  # seeded 0.62-rate paid claims


def test_scorecard_handles_payer_with_no_denials():
    card = payer_scorecard([claim()])["PayerA"]
    assert card["top_denial_reason"] is None and card["denial_rate"] == 0.0
