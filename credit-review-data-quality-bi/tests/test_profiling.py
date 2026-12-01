"""Tests for the dataset profiler (profiling.py)."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from credit_review_bi import build_dataset
from credit_review_bi.profiling import profile_table, key_candidates


def test_profiles_every_loan_column():
    ds = build_dataset()
    profiles = {p.name: p for p in profile_table(ds.loans)}
    assert set(profiles) == {"loan_id", "borrower", "segment", "outstanding",
                             "risk_rating", "review_due", "status"}
    assert profiles["outstanding"].inferred_type == "float"
    assert profiles["risk_rating"].rows == len(ds.loans)


def test_numeric_profile_has_range_and_mean():
    ds = build_dataset()
    profiles = {p.name: p for p in profile_table(ds.loans)}
    out = profiles["outstanding"]
    assert out.minimum == -500.0  # the planted negative balance
    assert out.maximum > out.minimum
    assert out.mean is not None


def test_expected_values_flag_unexpected_segment():
    rows = [{"segment": "Commercial"}, {"segment": "Retail"}]
    (profile,) = profile_table(rows, expected={"segment": {"Commercial", "CRE"}})
    assert any("outside the expected set" in a for a in profile.anomalies)


def test_duplicate_loan_id_is_not_a_key_candidate():
    ds = build_dataset()
    candidates = key_candidates(ds.loans)
    # loan_id has a planted duplicate (LN-0001 twice), so it must not be
    # offered as a key; borrower names repeat too. Findings ids are unique.
    assert "loan_id" not in candidates
    assert "finding_id" in key_candidates(ds.findings)


def test_constant_column_is_flagged():
    rows = [{"started": "2026-01-05"}, {"started": "2026-01-05"}]
    (profile,) = profile_table(rows)
    assert any("constant" in a for a in profile.anomalies)
