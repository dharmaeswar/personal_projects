"""Governed pharmacy data products tests (UHG Data Engineer extension)."""
from claims_etl.governed_products import (
    finance_aggregate, join_claims_enrollment_formulary, lineage_record,
    mask_phi, reconcile, sas_modernization_check, snowflake_ddl_is_wellformed,
    validate_enrollment)

ENR = [{"member_id": "M1", "plan_code": "MAPD", "effective_date": "2026-01-01",
        "term_date": "2026-12-31"},
       {"member_id": "M2", "plan_code": "PDP", "effective_date": "2026-06-01",
        "term_date": "2026-12-31"}]
FORM = [{"ndc": "00000000001", "tier": 1, "prior_auth_required": False},
        {"ndc": "00000000002", "tier": 3, "prior_auth_required": True}]
CLAIMS = [
    {"claim_id": "C1", "member_id": "M1", "ndc": "00000000001",
     "fill_date": "2026-03-05", "paid_amount": 10.50, "prior_auth_status": None},
    {"claim_id": "C2", "member_id": "M1", "ndc": "00000000002",
     "fill_date": "2026-03-20", "paid_amount": 200.00, "prior_auth_status": "APPROVED"},
    {"claim_id": "C3", "member_id": "M2", "ndc": "00000000001",
     "fill_date": "2026-03-01", "paid_amount": 9.00, "prior_auth_status": None},
    {"claim_id": "C4", "member_id": "M1", "ndc": "00000000002",
     "fill_date": "2026-04-01", "paid_amount": 200.00, "prior_auth_status": "DENIED"},
    {"claim_id": "C5", "member_id": "M1", "ndc": "99999999999",
     "fill_date": "2026-04-02", "paid_amount": 5.00, "prior_auth_status": None},
]


def test_mask_phi_hashes_and_does_not_mutate():
    row = {"member_id": "M1", "paid_amount": 1.0}
    masked = mask_phi(row)
    assert masked["member_id"].startswith("MASKED-")
    assert row["member_id"] == "M1" and masked["paid_amount"] == 1.0


def test_validate_enrollment_quarantines_bad_rows():
    rows = ENR + [dict(ENR[0]),
                  {"member_id": "M3", "plan_code": "", "effective_date": "2026-02-01",
                   "term_date": "2026-01-01"}]
    good, bad = validate_enrollment(rows)
    assert len(good) == 2 and len(bad) == 2


def test_join_quarantines_unenrolled_pa_and_offformulary():
    joined, quarantined = join_claims_enrollment_formulary(CLAIMS, ENR, FORM)
    assert [r["claim_id"] for r in joined] == ["C1", "C2"]
    reasons = {c["claim_id"]: r for c, r in quarantined}
    assert "not enrolled" in reasons["C3"][0]
    assert "prior authorization" in reasons["C4"][0]
    assert "not on formulary" in reasons["C5"][0]


def test_finance_aggregate_and_sas_equivalence():
    joined, _ = join_claims_enrollment_formulary(CLAIMS, ENR, FORM)
    agg = finance_aggregate(joined)
    assert agg == [{"plan_code": "MAPD", "tier": 1, "month": "2026-03",
                    "claims": 1, "paid": 10.50},
                   {"plan_code": "MAPD", "tier": 3, "month": "2026-03",
                    "claims": 1, "paid": 200.00}]
    assert sas_modernization_check(joined) is True


def test_reconcile_balances_and_lineage_checksum_stable():
    joined, quarantined = join_claims_enrollment_formulary(CLAIMS, ENR, FORM)
    rec = reconcile(len(CLAIMS), joined, quarantined)
    assert rec == {"source": 5, "joined": 2, "quarantined": 3, "balanced": True}
    lin1 = lineage_record("pharmacy_finance_monthly",
                          ["claims", "enrollment", "formulary"], joined, quarantined)
    lin2 = lineage_record("pharmacy_finance_monthly",
                          ["claims", "enrollment", "formulary"], joined, quarantined)
    assert lin1 == lin2 and lin1["joined_rows"] == 2


def test_snowflake_ddl_wellformed_not_executed():
    assert snowflake_ddl_is_wellformed() is True
