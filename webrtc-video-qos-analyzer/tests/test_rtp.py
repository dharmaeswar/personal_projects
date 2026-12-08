"""Tests for the synthetic RTP trace generator."""

from webrtc_qos.rtp import CLOCK_RATE, TraceConfig, generate_trace


def test_clean_trace_packet_count():
    cfg = TraceConfig(n_frames=30, packets_per_frame=8, seed=42)
    packets = generate_trace(cfg)
    assert len(packets) == 240


def test_trace_is_deterministic():
    cfg = TraceConfig(n_frames=30, seed=42)
    a = generate_trace(cfg)
    b = generate_trace(cfg)
    assert [(p.seq, p.timestamp, p.arrival_ms) for p in a] == [
        (p.seq, p.timestamp, p.arrival_ms) for p in b
    ]


def test_sequence_numbers_are_contiguous_when_no_loss():
    packets = generate_trace(TraceConfig(n_frames=30, loss_rate=0.0, seed=1))
    seqs = [p.seq for p in packets]
    assert seqs == list(range(seqs[0], seqs[0] + len(packets)))


def test_loss_drops_packets_but_keeps_sequence_gaps():
    packets = generate_trace(TraceConfig(n_frames=300, loss_rate=0.1, seed=3))
    seqs = [p.seq for p in packets]
    assert len(packets) < 300 * 8
    assert len(set(seqs)) == len(seqs)  # no duplicates
    assert max(seqs) - min(seqs) + 1 > len(packets)  # gaps exist


def test_marker_bits_mark_frame_ends():
    cfg = TraceConfig(n_frames=10, packets_per_frame=4, seed=5)
    packets = generate_trace(cfg)
    markers = [p for p in packets if p.marker]
    assert len(markers) == 10
    assert all(
        packets[i + 3].marker for i in range(0, len(packets), 4)
    )


def test_timestamps_advance_per_frame():
    packets = generate_trace(TraceConfig(n_frames=10, packets_per_frame=2, seed=5))
    frame0_ts = packets[0].timestamp
    frame1_ts = packets[2].timestamp
    assert frame1_ts - frame0_ts == int(CLOCK_RATE / 30)


def test_freeze_creates_arrival_gap():
    cfg = TraceConfig(
        n_frames=60, freeze_after_frame=30, freeze_ms=2000.0, seed=5
    )
    packets = generate_trace(cfg)
    arrivals = [p.arrival_ms for p in packets]
    gaps = [b - a for a, b in zip(arrivals, arrivals[1:])]
    assert max(gaps) >= 1500.0


def test_no_freeze_has_small_gaps():
    packets = generate_trace(TraceConfig(n_frames=60, jitter_ms=1.0, seed=5))
    arrivals = [p.arrival_ms for p in packets]
    gaps = [b - a for a, b in zip(arrivals, arrivals[1:])]
    assert max(gaps) < 500.0
