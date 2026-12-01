"""Tests for experimentation: known values, then planted-effect recovery."""

import math

from member_ops import experiments
from member_ops.data import generate


def test_norm_cdf():
    assert experiments.norm_cdf(0.0) == 0.5
    assert abs(experiments.norm_cdf(1.96) - 0.975) < 0.001
    assert abs(experiments.norm_cdf(-1.96) - 0.025) < 0.001


def test_t_cdf():
    assert experiments.t_cdf(0.0, 10) == 0.5
    # t = 2.228 with 10 df is the two-sided 5% critical value.
    assert abs(experiments.t_cdf(2.228, 10) - 0.975) < 0.002
    assert abs(experiments.t_cdf(-2.228, 10) - 0.025) < 0.002


def test_two_proportion_ztest_known():
    # 50/100 vs 60/100: diff 0.10, z ~ 1.42, p ~ 0.155.
    r = experiments.two_proportion_ztest(50, 100, 60, 100)
    assert abs(r["diff"] - 0.10) < 1e-9
    assert 0.13 < r["p"] < 0.18
    assert r["ci_low"] < 0.10 < r["ci_high"]
    # Identical groups: diff 0, p 1.
    r2 = experiments.two_proportion_ztest(50, 100, 50, 100)
    assert r2["diff"] == 0.0 and r2["p"] == 1.0


def test_welch_ttest_known():
    a = [1.0, 2.0, 3.0, 4.0, 5.0]
    b = [2.0, 3.0, 4.0, 5.0, 6.0]
    r = experiments.welch_ttest(a, b)
    assert abs(r["diff"] - 1.0) < 1e-9
    assert 0.1 < r["p"] < 0.5  # small samples, same spread: not significant
    assert r["df"] == 8.0
    c = [10.0, 11.0, 12.0, 13.0, 14.0, 15.0, 16.0, 17.0]
    r2 = experiments.welch_ttest(a, c)
    assert r2["p"] < 0.001


def test_sample_size_proportion():
    n = experiments.sample_size_proportion(0.70, 0.77)
    assert 400 < n < 1200
    assert isinstance(n, int)


def test_srm_check():
    balanced = experiments.srm_check([500, 510])
    assert balanced["p"] > 0.05
    skewed = experiments.srm_check([700, 300])
    assert skewed["p"] < 0.001


def test_ab_recovers_planted_tooling_effect():
    _, contacts = generate(seed=7)
    fcr = experiments.ab_test(contacts, metric="first_contact_resolution",
                              weeks=range(7, 13))
    # Planted FCR lift is +0.07.
    assert 0.03 < fcr["diff"] < 0.12
    assert fcr["p"] < 0.01
    aht = experiments.ab_test(contacts, metric="handle_time_sec",
                              weeks=range(7, 13))
    # Planted handle-time cut is ~10%.
    assert aht["diff"] < 0
    assert aht["treatment_mean"] < 0.95 * aht["control_mean"]
    assert aht["p"] < 0.05


def test_did_recovers_planted_ivr_redesign():
    _, contacts = generate(seed=7)
    # Containment is only defined for self-serve contacts; the DiD runs on
    # IVR/chatbot contacts so the lift is not diluted by the self-serve share.
    ss = [c for c in contacts if c["channel"] in ("ivr", "chatbot")]
    did = experiments.did_estimate(ss, treated_group="lending",
                                   metric="contained")
    # Planted lending IVR containment lift is +0.10.
    assert did is not None
    assert 0.04 < did["did"] < 0.16
    assert did["treated_post"] > did["treated_pre"]
    assert did["ci_low"] > 0  # lift is distinguishable from zero
