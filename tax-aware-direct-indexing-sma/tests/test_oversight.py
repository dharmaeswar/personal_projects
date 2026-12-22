import math

import pytest

from sma.oversight import (active_return, brinson_attribution,
                           cross_account_dispersion, exposure_drift,
                           flag_anomalies, oversight_report, tracking_error)


def test_tracking_error_zero_when_identical():
    r = [0.01, -0.02, 0.005, 0.003]
    assert tracking_error(r, r) == 0.0


def test_tracking_error_annualises():
    port = [0.02, 0.0, 0.02, 0.0]
    bench = [0.01, 0.01, 0.01, 0.01]
    # active = [.01,-.01,.01,-.01], sample stdev = .011547, x sqrt(252)
    assert tracking_error(port, bench) == pytest.approx(0.011547 * math.sqrt(252), rel=1e-3)


def test_tracking_error_rejects_mismatch():
    with pytest.raises(ValueError):
        tracking_error([0.01], [0.01, 0.02])


def test_active_return_compounds():
    assert active_return([0.10, 0.10], [0.0, 0.0]) == pytest.approx(0.21)


def test_brinson_sums_to_active_return():
    pw = {"tech": 0.6, "energy": 0.4}
    bw = {"tech": 0.5, "energy": 0.5}
    pr = {"tech": 0.12, "energy": 0.02}
    br = {"tech": 0.10, "energy": 0.04}
    out = brinson_attribution(pw, bw, pr, br)
    port_total = sum(pw[s] * pr[s] for s in pw)
    bench_total = sum(bw[s] * br[s] for s in bw)
    assert out["total"]["total"] == pytest.approx(port_total - bench_total)
    for s in pw:
        seg = out[s]
        assert seg["total"] == pytest.approx(
            seg["allocation"] + seg["selection"] + seg["interaction"])


def test_exposure_drift_sorted_by_size():
    drift = exposure_drift({"a": 0.75, "b": 0.25}, {"a": 0.5, "b": 0.5})
    assert list(drift) == ["a", "b"]
    assert drift["a"] == pytest.approx(0.25)


def test_flag_anomalies_finds_outlier():
    series = [0.001] * 20 + [0.05]
    assert flag_anomalies(series, z_threshold=3.0) == [20]
    assert flag_anomalies([0.01, 0.01, 0.01]) == []


def test_cross_account_dispersion():
    out = cross_account_dispersion({"a": 0.01, "b": -0.01, "c": 0.02})
    assert out["accounts"] == 3
    assert out["mean"] == pytest.approx(0.02 / 3)
    assert out["min"] == -0.01 and out["max"] == 0.02


def test_oversight_report_bundles_checks():
    port = [0.011, -0.009, 0.012, 0.004] * 10
    bench = [0.010, -0.010, 0.010, 0.005] * 10
    rep = oversight_report(port, bench, {"tech": 0.6, "energy": 0.4},
                           {"tech": 0.5, "energy": 0.5},
                           {"tech": 0.12, "energy": 0.02},
                           {"tech": 0.10, "energy": 0.04})
    assert rep["tracking_error"] > 0
    assert "total" in rep["attribution"]
    assert rep["anomaly_days"] == []
