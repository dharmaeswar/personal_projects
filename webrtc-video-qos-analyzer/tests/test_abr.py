"""Tests for the adaptive-bitrate controller and simulcast selection."""

from webrtc_qos.abr import AbrConfig, bandwidth_trace, pick_layer, run_abr


def test_pick_layer_thresholds():
    assert pick_layer(100.0) == "low"
    assert pick_layer(900.0) == "mid"
    assert pick_layer(2500.0) == "high"
    assert pick_layer(10000.0) == "high"


def test_bandwidth_trace_has_congestion_dip():
    trace = bandwidth_trace(AbrConfig(seconds=60, dip_start=20, dip_end=40))
    assert len(trace) == 60
    assert sum(trace[20:40]) / 20 < sum(trace[0:20]) / 20


def test_abr_drops_layer_during_dip():
    steps = run_abr(AbrConfig(seconds=60, dip_start=20, dip_end=40))
    before = {s.layer for s in steps[10:20]}
    during = {s.layer for s in steps[30:40]}
    assert "high" in before
    assert "high" not in during
    assert "low" in during


def test_abr_recovers_after_dip():
    steps = run_abr(AbrConfig(seconds=60, dip_start=20, dip_end=40))
    after = {s.layer for s in steps[50:60]}
    assert "high" in after


def test_abr_estimate_tracks_bandwidth_outside_dip():
    steps = run_abr(AbrConfig(seconds=60))
    # Outside the congestion dip the estimate must not run ahead of the
    # measured bandwidth; inside the dip it lags while it backs off.
    for s in steps:
        if s.second < 20 or s.second >= 45:
            assert s.estimated_kbps <= s.bandwidth_kbps * 1.05 + 1.0
    dip_estimates = [s.estimated_kbps for s in steps[35:40]]
    assert max(dip_estimates) < 1200.0


def test_abr_target_matches_layer():
    from webrtc_qos.abr import SIMULCAST_LAYERS

    ladder = dict(SIMULCAST_LAYERS)
    for s in run_abr(AbrConfig(seconds=30)):
        assert s.target_kbps == ladder[s.layer]
