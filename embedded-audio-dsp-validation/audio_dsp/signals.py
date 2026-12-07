"""Synthetic audio signals (seeded, deterministic — no real audio)."""

import math
import random


def sine_wave(freq_hz, sample_rate, duration_s, amplitude=0.5, phase=0.0):
    """A pure sine at ``freq_hz``; returns a list of floats."""
    n = int(sample_rate * duration_s)
    return [
        amplitude * math.sin(2.0 * math.pi * freq_hz * i / sample_rate + phase)
        for i in range(n)
    ]


def white_noise(duration_s, sample_rate, amplitude=0.3, seed=42):
    """Seeded pseudo-random white noise in [-amplitude, amplitude]."""
    rng = random.Random(seed)
    n = int(sample_rate * duration_s)
    return [rng.uniform(-amplitude, amplitude) for _ in range(n)]


def chirp(f0_hz, f1_hz, sample_rate, duration_s, amplitude=0.5):
    """Linear frequency sweep from ``f0_hz`` to ``f1_hz``."""
    n = int(sample_rate * duration_s)
    out = []
    for i in range(n):
        t = i / sample_rate
        phase = 2.0 * math.pi * (f0_hz * t + 0.5 * (f1_hz - f0_hz) * t * t / duration_s)
        out.append(amplitude * math.sin(phase))
    return out


def mix(a, b, gain_b=1.0):
    """Sample-wise sum of two signals (shorter one zero-padded)."""
    n = max(len(a), len(b))
    return [
        (a[i] if i < len(a) else 0.0) + gain_b * (b[i] if i < len(b) else 0.0)
        for i in range(n)
    ]


def rms(signal):
    if not signal:
        return 0.0
    return math.sqrt(sum(x * x for x in signal) / len(signal))


def peak(signal):
    return max((abs(x) for x in signal), default=0.0)


def clipping_ratio(signal, threshold=0.999):
    """Fraction of samples at or beyond the clipping threshold."""
    if not signal:
        return 0.0
    clipped = sum(1 for x in signal if abs(x) >= threshold)
    return clipped / len(signal)
