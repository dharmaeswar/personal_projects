"""QoS metrics over RTP traces (RFC 3550).

- Interarrival jitter: the RFC 3550 estimator J, updated per packet
  from the difference between RTP-timestamp spacing and arrival spacing.
- Packet loss: missing sequence numbers over the observed range, as a
  fraction and as a count.
- Bitrate: bytes received over the trace span.
- Freezes: gaps between consecutive frame completions (marker packets)
  longer than a threshold; each freeze is reported with its length.
- Frame rate: completed frames over the trace span.
"""

from __future__ import annotations

from dataclasses import dataclass

from .rtp import CLOCK_RATE, RtpPacket


@dataclass
class QoSMetrics:
    packets_received: int
    packets_expected: int
    packets_lost: int
    loss_fraction: float  # 0..1
    jitter_ms: float  # RFC 3550 interarrival jitter
    bitrate_kbps: float
    frames_completed: int
    frame_rate_fps: float
    freeze_count: int
    freeze_total_ms: float
    max_freeze_ms: float
    duration_ms: float


def compute_metrics(
    packets: list[RtpPacket], freeze_threshold_ms: float = 500.0
) -> QoSMetrics:
    if not packets:
        return QoSMetrics(0, 0, 0, 0.0, 0.0, 0.0, 0, 0.0, 0, 0.0, 0.0, 0.0)
    packets = sorted(packets, key=lambda p: p.arrival_ms)
    first_seq = min(p.seq for p in packets)
    last_seq = max(p.seq for p in packets)
    expected = last_seq - first_seq + 1
    lost = expected - len(packets)
    loss_fraction = lost / expected if expected else 0.0

    # RFC 3550 jitter: J = J + (|D| - J) / 16, D in timestamp units.
    jitter = 0.0
    prev: RtpPacket | None = None
    for p in packets:
        if prev is not None:
            arrival_diff_ms = p.arrival_ms - prev.arrival_ms
            ts_diff_ms = (p.timestamp - prev.timestamp) / CLOCK_RATE * 1000
            d_ms = abs(arrival_diff_ms - ts_diff_ms)
            jitter += (d_ms - jitter) / 16.0
        prev = p

    duration_ms = packets[-1].arrival_ms - packets[0].arrival_ms
    total_bytes = sum(p.size_bytes for p in packets)
    bitrate_kbps = (
        total_bytes * 8 / (duration_ms / 1000) / 1000 if duration_ms > 0 else 0.0
    )

    # Frames complete at marker packets; freeze = long gap between frames.
    frame_times = [p.arrival_ms for p in packets if p.marker]
    freezes: list[float] = []
    for a, b in zip(frame_times, frame_times[1:]):
        gap = b - a
        if gap > freeze_threshold_ms:
            freezes.append(gap)
    frames = len(frame_times)
    frame_rate = frames / (duration_ms / 1000) if duration_ms > 0 else 0.0

    return QoSMetrics(
        packets_received=len(packets),
        packets_expected=expected,
        packets_lost=lost,
        loss_fraction=round(loss_fraction, 6),
        jitter_ms=round(jitter, 3),
        bitrate_kbps=round(bitrate_kbps, 1),
        frames_completed=frames,
        frame_rate_fps=round(frame_rate, 2),
        freeze_count=len(freezes),
        freeze_total_ms=round(sum(freezes), 1),
        max_freeze_ms=round(max(freezes), 1) if freezes else 0.0,
        duration_ms=round(duration_ms, 1),
    )
