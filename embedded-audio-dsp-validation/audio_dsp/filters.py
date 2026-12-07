"""FIR filtering: windowed-sinc low-pass design and direct convolution."""

import math


def _sinc(x):
    if abs(x) < 1e-12:
        return 1.0
    return math.sin(math.pi * x) / (math.pi * x)


def fir_lowpass(num_taps, cutoff_hz, sample_rate):
    """Hamming-windowed sinc low-pass FIR taps (odd ``num_taps``).

    Cutoff is the -6 dB point of the ideal response. Taps sum to ~1.0.
    """
    if num_taps % 2 == 0:
        raise ValueError("num_taps must be odd")
    if not 0 < cutoff_hz < sample_rate / 2:
        raise ValueError("cutoff_hz must be between 0 and Nyquist")
    m = (num_taps - 1) // 2
    fc = 2.0 * cutoff_hz / sample_rate
    taps = []
    for n in range(num_taps):
        k = n - m
        ideal = fc * _sinc(fc * k)
        window = 0.54 - 0.46 * math.cos(2.0 * math.pi * n / (num_taps - 1))
        taps.append(ideal * window)
    total = sum(taps)
    return [t / total for t in taps]


def apply_fir(signal, taps):
    """Direct-form convolution (zero-padded start), same length as input."""
    m = len(taps)
    out = []
    for i in range(len(signal)):
        acc = 0.0
        for k in range(m):
            j = i - k
            if j >= 0:
                acc += taps[k] * signal[j]
        out.append(acc)
    return out


def one_pole_lowpass(signal, alpha):
    """First-order IIR low-pass: y[n] = y[n-1] + alpha * (x[n] - y[n-1])."""
    if not 0.0 < alpha <= 1.0:
        raise ValueError("alpha must be in (0, 1]")
    out = []
    y = 0.0
    for x in signal:
        y = y + alpha * (x - y)
        out.append(y)
    return out


def moving_average(signal, window):
    """Simple moving-average smoother of length ``window``."""
    if window < 1:
        raise ValueError("window must be >= 1")
    out = []
    acc = 0.0
    for i, x in enumerate(signal):
        acc += x
        if i >= window:
            acc -= signal[i - window]
        count = min(i + 1, window)
        out.append(acc / count)
    return out
