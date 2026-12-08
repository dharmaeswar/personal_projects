"""Synthetic RTP packet traces for WebRTC video (RFC 3550).

Generates seeded, deterministic packet streams a video sender would
produce: 90 kHz RTP timestamps, sequence numbers, marker bits at frame
boundaries, and per-packet sizes. Loss, jitter and freeze faults can be
injected at chosen rates so the metrics module has known ground truth
to measure against. Nothing here touches a real network or codec.
"""

from __future__ import annotations

import random
from dataclasses import dataclass

CLOCK_RATE = 90000  # RTP clock for video
FRAME_INTERVAL_MS = 1000 / 30  # 30 fps


@dataclass
class RtpPacket:
    seq: int
    timestamp: int  # RTP timestamp units (90 kHz)
    arrival_ms: float  # simulated arrival time at the receiver
    size_bytes: int
    marker: bool  # True on the last packet of a video frame
    payload_type: int = 96


@dataclass
class TraceConfig:
    n_frames: int = 300  # 10 seconds at 30 fps
    packets_per_frame: int = 8
    loss_rate: float = 0.0  # fraction of packets dropped
    jitter_ms: float = 0.0  # std dev of added network jitter
    freeze_after_frame: int | None = None  # freeze: no packets after this frame
    freeze_ms: float = 0.0  # length of the freeze gap
    base_size_bytes: int = 1200
    seed: int = 42


def generate_trace(cfg: TraceConfig) -> list[RtpPacket]:
    """Generate a seeded RTP trace. Deterministic for a given config."""
    rng = random.Random(cfg.seed)
    packets: list[RtpPacket] = []
    seq = rng.randint(1, 1000)
    ts = rng.randint(0, 1_000_000)
    send_ms = 0.0
    ts_step = int(CLOCK_RATE * FRAME_INTERVAL_MS / 1000)
    for frame in range(cfg.n_frames):
        if (
            cfg.freeze_after_frame is not None
            and frame > cfg.freeze_after_frame
            and cfg.freeze_ms > 0
        ):
            # Freeze: sender stalls; clock advances by the freeze length
            # once, then resumes. Modelled as a gap before this frame.
            send_ms += cfg.freeze_ms
            ts += int(CLOCK_RATE * cfg.freeze_ms / 1000)
        for p in range(cfg.packets_per_frame):
            if rng.random() < cfg.loss_rate:
                seq += 1  # lost packet still consumed a sequence number
                continue
            arrival = send_ms + rng.gauss(0, cfg.jitter_ms)
            packets.append(
                RtpPacket(
                    seq=seq,
                    timestamp=ts,
                    arrival_ms=round(arrival, 3),
                    size_bytes=max(
                        100,
                        int(rng.gauss(cfg.base_size_bytes, cfg.base_size_bytes * 0.1)),
                    ),
                    marker=(p == cfg.packets_per_frame - 1),
                )
            )
            seq += 1
        send_ms += FRAME_INTERVAL_MS
        ts += ts_step
    return packets
