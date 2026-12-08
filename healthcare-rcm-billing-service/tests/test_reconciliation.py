"""Tests for billing reconciliation: paid, underpaid, denied, unmatched."""

from rcm_billing.edi import parse_claim
from rcm_billing.models import ClaimStatus, RemittanceLine
from rcm_billing.reconciliation import reconcile


def make_claim(claim_id, total=15000):
    return parse_claim({
        "claim_id": claim_id,
        "member_id": "MBR-000123",
        "provider_id": "PROV-77",
        "payer_id": "PAYER-A",
        "service_date": "2026-11-20",
        "lines": [{"procedure_code": "99213", "units": 1, "charge_cents": total}],
    })


def test_paid_in_full():
    claims = {"CLM-1": make_claim("CLM-1")}
    report = reconcile(claims, [RemittanceLine(claim_id="CLM-1", paid_cents=15000)])
    assert report.entries[0].status == ClaimStatus.PAID_IN_FULL
    assert claims["CLM-1"].status == ClaimStatus.PAID_IN_FULL
    assert report.total_outstanding_cents == 0


def test_overpayment_counts_as_paid_in_full():
    claims = {"CLM-1": make_claim("CLM-1")}
    report = reconcile(claims, [RemittanceLine(claim_id="CLM-1", paid_cents=16000)])
    assert report.entries[0].status == ClaimStatus.PAID_IN_FULL


def test_underpaid():
    claims = {"CLM-1": make_claim("CLM-1")}
    report = reconcile(claims, [RemittanceLine(
        claim_id="CLM-1", paid_cents=10000, adjustment_reason="CO-45 charge exceeds fee schedule")])
    assert report.entries[0].status == ClaimStatus.UNDERPAID
    assert report.exception_count == 1
    assert report.total_outstanding_cents == 5000


def test_denied_line():
    claims = {"CLM-1": make_claim("CLM-1")}
    report = reconcile(claims, [RemittanceLine(
        claim_id="CLM-1", paid_cents=0, denied=True, adjustment_reason="CO-16 missing info")])
    assert report.entries[0].status == ClaimStatus.DENIED
    assert "CO-16" in report.entries[0].reason


def test_zero_paid_with_adjustment_reason_is_denied():
    claims = {"CLM-1": make_claim("CLM-1")}
    report = reconcile(claims, [RemittanceLine(
        claim_id="CLM-1", paid_cents=0, adjustment_reason="PR-1 deductible")])
    assert report.entries[0].status == ClaimStatus.DENIED


def test_unmatched_remittance_listed_not_crash():
    claims = {"CLM-1": make_claim("CLM-1")}
    report = reconcile(claims, [RemittanceLine(claim_id="CLM-9999", paid_cents=5000)])
    assert report.unmatched_remittances == ["CLM-9999"]
    assert report.entries == []


def test_report_totals_across_claims():
    claims = {"CLM-1": make_claim("CLM-1", 15000), "CLM-2": make_claim("CLM-2", 20000)}
    report = reconcile(claims, [
        RemittanceLine(claim_id="CLM-1", paid_cents=15000),
        RemittanceLine(claim_id="CLM-2", paid_cents=12000, adjustment_reason="CO-45"),
    ])
    assert report.total_billed_cents == 35000
    assert report.total_paid_cents == 27000
    assert report.total_outstanding_cents == 8000
    assert report.exception_count == 1
