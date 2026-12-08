"""Adaptive-bitrate control and simulcast layer selection.

Models the decisions a WebRTC sender makes under a changing network:
a GCC-style AIMD controller reacts to measured loss and jitter, and a
simulcast selector picks the highest layer (low / mid / high) whose
bitrate fits the current bandwidth estimate. The bandwidth trace is a
seeded synthetic series; the controller output is a per-second ladder
of (estimated bandwidth, target bitrate, simulcast layer).
"""

from __future__ import annotations

import random
from dataclasses import dataclass

SIMULCAST_LAYERS = [
    ("low", 250),   # kbps
    ("mid", 900),
    ("high", 2500),
]


@dataclass
class AbrStep:
    second: int
    bandwidth_kbps: float
    estimated_kbps: float
    target_kbps: float
    layer: str


@dataclass
class AbrConfig:
    seconds: int = 60
    base_bandwidth_kbps: float = 3000.0
    dip_start: int = 20  # congestion dip begins
    dip_end: int = 40  # congestion dip ends
    dip_bandwidth_kbps: float = 600.0
    seed: int = 7


def bandwidth_trace(cfg: AbrConfig) -> list[float]:
    """Seeded synthetic available-bandwidth series with one congestion dip."""
    rng = random.Random(cfg.seed)
    trace: list[float] = []
    for s in range(cfg.seconds):
        base = (
            cfg.dip_bandwidth_kbps
            if cfg.dip_start <= s < cfg.dip_end
            else cfg.base_bandwidth_kbps
        )
        trace.append(max(100.0, base + rng.gauss(0, base * 0.05)))
    return trace


def pick_layer(estimated_kbps: float) -> str:
    """Highest simulcast layer whose bitrate fits the estimate."""
    layer = "low"
    for name, kbps in SIMULCAST_LAYERS:
        if estimated_kbps >= kbps:
            layer = name
    return layer


def run_abr(cfg: AbrConfig) -> list[AbrStep]:
    """AIMD controller: probe up slowly, back off fast on congestion.

    The dip is treated as congestion (loss/jitter signal): the estimate
    halves each second inside the dip and grows 5% per second outside
    it, capped at the measured bandwidth.
    """
    trace = bandwidth_trace(cfg)
    steps: list[AbrStep] = []
    estimate = trace[0]
    for s, bw in enumerate(trace):
        congested = cfg.dip_start <= s < cfg.dip_end
        if congested:
            # Congestion signal: track the measured bandwidth with smoothing.
            estimate = max(150.0, 0.7 * estimate + 0.3 * bw)
        else:
            estimate = min(bw, estimate * 1.12)
        layer = pick_layer(estimate)
        target = dict(SIMULCAST_LAYERS)[layer]
        steps.append(
            AbrStep(
                second=s,
                bandwidth_kbps=round(bw, 1),
                estimated_kbps=round(estimate, 1),
                target_kbps=target,
                layer=layer,
            )
        )
    return steps
