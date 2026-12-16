import numpy as np
import pandas as pd

from fraud_validation.identity_integrity import (
    generate_account_activity,
    identity_integrity_report,
    identity_risk_score,
    pick_threshold,
    threshold_tradeoffs,
    two_proportion_ztest,
)


def test_seeded_generation_reproducible_and_rare():
    a, b = generate_account_activity(), generate_account_activity()
    pd.testing.assert_frame_equal(a, b)
    assert 0.002 < a["is_bad_actor"].mean() < 0.05


def test_score_bounds_and_signal_ordering():
    df = generate_account_activity()
    score = identity_risk_score(df)
    assert ((score >= 0) & (score < 1)).all()
    risky = df["impossible_travel"] == 1
    assert score[risky].mean() > score[~risky].mean()


def test_tradeoffs_monotone():
    t = threshold_tradeoffs(generate_account_activity())
    assert t["fraud_capture"].is_monotonic_decreasing
    assert t["genuine_friction"].is_monotonic_decreasing
    assert (t["precision"].between(0, 1)).all()


def test_pick_threshold_respects_friction_budget():
    report = identity_integrity_report()
    pick = report["picked"]
    assert pick["within_budget"] and pick["genuine_friction"] <= 0.01
    assert pick["fraud_capture"] > 0


def test_pick_threshold_empty_budget():
    t = pd.DataFrame({"threshold": [0.1], "fraud_capture": [0.5],
                      "genuine_friction": [0.5]})
    assert pick_threshold(t, 0.001)["threshold"] is None


def test_two_proportion_ztest_known_direction():
    r = two_proportion_ztest(56, 4000, 80, 4000)
    assert r["diff"] < 0 and r["z"] < 0 and 0 < r["p_value"] < 1
    same = two_proportion_ztest(50, 1000, 50, 1000)
    assert same["diff"] == 0 and same["p_value"] == 1.0


def test_report_shape():
    r = identity_integrity_report()
    assert r["n_accounts"] == 20_000 and len(r["tradeoffs"]) == 6
    assert r["experiment"]["treatment_rate"] >= 0
