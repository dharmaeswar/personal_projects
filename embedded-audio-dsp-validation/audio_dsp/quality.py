"""Audio quality metrics: SNR, total harmonic distortion, and the lag
between two signals (cross-correlation), plus a pass/fail quality gate
of the kind a device-level audio test would assert.
"""

import math

from .signals import rms


def snr_db(signal, noise):
    """Signal-to-noise ratio in dB from a clean signal and a noise signal."""
    p_sig = sum(x * x for x in signal) / max(len(signal), 1)
    p_noise = sum(x * x for x in noise) / max(len(noise), 1)
    if p_noise <= 0.0:
        return float("inf")
    if p_sig <= 0.0:
        return float("-inf")
    return 10.0 * math.log10(p_sig / p_noise)


def _dft_magnitudes(signal, max_bin=None):
    """Naive DFT magnitudes (fine for the short test windows used here)."""
    n = len(signal)
    limit = max_bin if max_bin is not None else n // 2
    mags = []
    for k in range(limit + 1):
        re = 0.0
        im = 0.0
        for t, x in enumerate(signal):
            angle = -2.0 * math.pi * k * t / n
            re += x * math.cos(angle)
            im += x * math.sin(angle)
        mags.append(math.hypot(re, im))
    return mags


def thd_db(signal, fundamental_bin, harmonics=5):
    """Total harmonic distortion in dB for a tone at ``fundamental_bin``.

    ``signal`` should be one whole number of periods of the tone so the
    fundamental lands on a single DFT bin. Returns dB (more negative is
    cleaner); ``-inf`` when there is no measurable distortion.
    """
    mags = _dft_magnitudes(signal, max_bin=fundamental_bin * harmonics)
    fund = mags[fundamental_bin] if fundamental_bin < len(mags) else 0.0
    if fund <= 0.0:
        return float("inf")
    harm_power = 0.0
    for h in range(2, harmonics + 1):
        idx = fundamental_bin * h
        if idx < len(mags):
            harm_power += mags[idx] * mags[idx]
    if harm_power <= 0.0:
        return float("-inf")
    return 10.0 * math.log10(harm_power / (fund * fund))


def best_lag(reference, delayed, max_lag):
    """Lag (samples) that best aligns ``delayed`` to ``reference``.

    Positive lag means ``delayed`` trails ``reference`` by that many
    samples. Uses normalised cross-correlation over the overlap.
    """
    best = 0
    best_score = -1.0
    for lag in range(-max_lag, max_lag + 1):
        num = 0.0
        den_a = 0.0
        den_b = 0.0
        for i in range(len(reference)):
            j = i + lag
            if 0 <= j < len(delayed):
                a = reference[i]
                b = delayed[j]
                num += a * b
                den_a += a * a
                den_b += b * b
        if den_a > 0.0 and den_b > 0.0:
            score = num / math.sqrt(den_a * den_b)
            if score > best_score:
                best_score = score
                best = lag
    return best


def quality_gate(metrics, thresholds):
    """Pass/fail gate: every metric must meet its threshold.

    ``metrics`` maps name -> value; ``thresholds`` maps name ->
    ("min", value) or ("max", value). Returns (passed, failures list).
    """
    failures = []
    for name, (kind, limit) in thresholds.items():
        value = metrics.get(name)
        if value is None:
            failures.append(f"{name}: missing")
        elif kind == "min" and value < limit:
            failures.append(f"{name}: {value:.2f} < min {limit}")
        elif kind == "max" and value > limit:
            failures.append(f"{name}: {value:.2f} > max {limit}")
    return (not failures), failures
