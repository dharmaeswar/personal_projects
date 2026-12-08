"""Tests for RFC 3550 QoS metrics."""

from webrtc_qos.metrics import compute_metrics
from webrtc_qos.rtp import TraceConfig, generate_trace


def test_clean_trace_metrics():
    packets = generate_trace(TraceConfig(n_frames=300, loss_rate=0.0, jitter_ms=0.0, seed=42))
    m = compute_metrics(packets)
    assert m.packets_lost == 0
    assert m.loss_fraction == 0.0
    assert m.jitter_ms == 0.0
    assert m.frames_completed == 300
    assert 29.0 <= m.frame_rate_fps <= 31.0
    assert m.freeze_count == 0


def test_loss_is_measured():
    packets = generate_trace(TraceConfig(n_frames=300, loss_rate=0.05, seed=11))
    m = compute_metrics(packets)
    assert m.packets_lost > 0
    assert 0.03 < m.loss_fraction < 0.07


def test_jitter_grows_with_injected_jitter():
    low = compute_metrics(generate_trace(TraceConfig(n_frames=300, jitter_ms=2.0, seed=9)))
    high = compute_metrics(generate_trace(TraceConfig(n_frames=300, jitter_ms=40.0, seed=9)))
    assert high.jitter_ms > low.jitter_ms
    assert high.jitter_ms > 10.0


def test_freeze_is_detected():
    packets = generate_trace(
        TraceConfig(n_frames=60, freeze_after_frame=30, freeze_ms=2000.0, seed=5)
    )
    m = compute_metrics(packets)
    assert m.freeze_count >= 1
    assert m.max_freeze_ms >= 1500.0


def test_bitrate_is_positive_and_sane():
    packets = generate_trace(TraceConfig(n_frames=300, seed=42))
    m = compute_metrics(packets)
    # 2400 packets x ~1200 bytes over ~10 s -> ~2.3 Mbps
    assert 1500.0 < m.bitrate_kbps < 3500.0


def test_empty_trace_metrics():
    m = compute_metrics([])
    assert m.packets_received == 0
    assert m.loss_fraction == 0.0
    assert m.freeze_count == 0


def test_single_packet_trace():
    packets = generate_trace(TraceConfig(n_frames=1, packets_per_frame=1, seed=1))
    m = compute_metrics(packets)
    assert m.packets_received == 1
    assert m.frames_completed == 1
