"""Tests for source-to-target mapping specs (mapping.py)."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from credit_review_bi import build_dataset
from credit_review_bi.mapping import LOAN_MAPPINGS, apply_mappings, reconcile


def test_every_source_row_is_mapped_or_excepted():
    ds = build_dataset()
    mapped, exceptions = apply_mappings(ds.loans, LOAN_MAPPINGS)
    assert len(mapped) + len(exceptions) == len(ds.loans)


def test_missing_risk_rating_is_rejected_with_reason():
    ds = build_dataset()
    _, exceptions = apply_mappings(ds.loans, LOAN_MAPPINGS)
    reasons = {(e["row"]["loan_id"], e["field"]) for e in exceptions}
    # LN-9999 is planted with a null risk rating; the rule rejects it.
    assert ("LN-9999", "risk_rating") in reasons


def test_transforms_apply():
    rows = [{"loan_id": "LN-1", "segment": "cre", "outstanding": 10.0,
             "risk_rating": 2, "status": "Watch"}]
    mapped, exceptions = apply_mappings(rows, LOAN_MAPPINGS)
    assert exceptions == []
    assert mapped == [{"portfolio_loan_key": "LN-1",
                       "portfolio_segment": "CRE",
                       "outstanding_usd": 10.0,
                       "credit_risk_rating": 2,
                       "loan_status": "OPEN_WATCH"}]


def test_unmapped_status_value_is_rejected():
    rows = [{"loan_id": "LN-2", "segment": "CRE", "outstanding": 5.0,
             "risk_rating": 1, "status": "Frozen"}]
    mapped, exceptions = apply_mappings(rows, LOAN_MAPPINGS)
    assert mapped == []
    assert exceptions[0]["field"] == "status"


def test_reconciliation_balances_counts_and_amounts():
    ds = build_dataset()
    mapped, exceptions = apply_mappings(ds.loans, LOAN_MAPPINGS)
    result = reconcile(ds.loans, mapped, exceptions,
                       source_amount_field="outstanding",
                       target_amount_field="outstanding_usd")
    assert result["counts_balance"] is True
    assert result["amounts_balance"] is True
