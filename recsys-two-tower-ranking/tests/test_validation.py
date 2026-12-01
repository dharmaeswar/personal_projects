"""Tests for model-validation gates, drift detection, and consistency."""

import numpy as np
import pandas as pd

from recsys.data import generate_interactions
from recsys.validation import (check_schema, data_quality_gates, drift_report,
                               offline_online_consistency, psi)


def _clean_df():
    return generate_interactions(n_users=20, n_items=30, n_days=3)


def test_schema_check_passes_on_clean_data_and_flags_missing_column():
    assert check_schema(_clean_df()) == []
    df = _clean_df().drop(columns=["price"])
    problems = check_schema(df)
    assert any("price" in p for p in problems)


def test_data_quality_gates_pass_on_clean_data():
    result = data_quality_gates(_clean_df())
    assert result["gates"]["all_passed"] is True
    assert result["n_quarantined"] == 0


def test_data_quality_gates_quarantine_bad_rows_with_reasons():
    df = _clean_df()
    bad = df.iloc[[0, 1, 2]].copy()
    bad.loc[bad.index[0], "price"] = -5.0            # bad price
    bad.loc[bad.index[1], "clicked"] = 0             # purchase w/o click
    bad.loc[bad.index[1], "purchased"] = 1
    bad.loc[bad.index[2], "price"] = np.nan          # null value
    df = pd.concat([df, bad], ignore_index=True)
    result = data_quality_gates(df)
    assert result["gates"]["all_passed"] is False
    assert result["n_quarantined"] >= 3
    reasons = set(result["quarantine"]["quarantine_reason"])
    assert {"bad_price", "bad_label", "null_value"} <= reasons


def test_duplicate_rows_are_quarantined():
    df = _clean_df()
    df = pd.concat([df, df.iloc[[0]]], ignore_index=True)
    result = data_quality_gates(df)
    assert result["gates"]["duplicate_row"] is False
    assert result["n_quarantined"] >= 1


def test_psi_zero_for_identical_distributions_and_large_for_shift():
    rng = np.random.default_rng(0)
    ref = rng.normal(0, 1, size=5000)
    same = rng.normal(0, 1, size=5000)
    shifted = rng.normal(2, 1, size=5000)
    assert psi(ref, same) < 0.1
    assert psi(ref, shifted) > 0.25


def test_drift_report_flags_status_correctly():
    rng = np.random.default_rng(0)
    ref = pd.DataFrame({"price": rng.normal(50, 10, size=2000)})
    current = pd.DataFrame({"price": rng.normal(50, 10, size=2000)})
    report = drift_report(ref, current, ["price"])
    assert report.iloc[0]["status"] == "stable"
    shifted = pd.DataFrame({"price": rng.normal(90, 10, size=2000)})
    report = drift_report(ref, shifted, ["price"])
    assert report.iloc[0]["status"] == "significant drift"


def test_offline_online_consistency():
    # Online rate close to offline -> consistent.
    ok = offline_online_consistency(offline_ctr=0.10, online_ctr=0.101,
                                    n_online=100_000)
    assert ok["consistent"] is True
    # Online rate far from offline -> inconsistent.
    bad = offline_online_consistency(offline_ctr=0.10, online_ctr=0.20,
                                     n_online=100_000)
    assert bad["consistent"] is False
    assert "INCONSISTENT" in bad["verdict"]
