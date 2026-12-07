"""Sample-rate conversion: linear-interpolation resampling and integer
downsampling with a moving-average anti-alias prefilter.

Mirrors what an embedded audio framework does when the microphone runs
at 48 kHz and the voice pipeline wants 16 kHz (or the reverse).
"""

from .filters import moving_average


def resample(signal, from_rate, to_rate):
    """Resample by linear interpolation between neighbouring samples."""
    if from_rate <= 0 or to_rate <= 0:
        raise ValueError("sample rates must be positive")
    if not signal:
        return []
    if from_rate == to_rate:
        return list(signal)
    ratio = from_rate / to_rate
    out_len = int(round(len(signal) * to_rate / from_rate))
    out = []
    for i in range(out_len):
        pos = i * ratio
        lo = int(pos)
        frac = pos - lo
        if lo + 1 < len(signal):
            out.append(signal[lo] * (1.0 - frac) + signal[lo + 1] * frac)
        else:
            out.append(signal[-1])
    return out


def downsample(signal, factor):
    """Integer downsampling with a moving-average anti-alias prefilter."""
    if factor < 1 or int(factor) != factor:
        raise ValueError("factor must be a positive integer")
    if factor == 1:
        return list(signal)
    filtered = moving_average(signal, factor)
    return filtered[::factor]


def upsample(signal, factor):
    """Integer upsampling by linear interpolation between samples."""
    if factor < 1 or int(factor) != factor:
        raise ValueError("factor must be a positive integer")
    if factor == 1:
        return list(signal)
    out = []
    for i in range(len(signal) - 1):
        out.append(signal[i])
        for k in range(1, factor):
            frac = k / factor
            out.append(signal[i] * (1.0 - frac) + signal[i + 1] * frac)
    out.append(signal[-1])
    return out
