"""Acoustic echo cancellation: NLMS adaptive filter (the AEC core).

The far-end (loudspeaker) signal leaks into the microphone through an
unknown echo path. NLMS adapts a filter to model that path and subtracts
the estimated echo, leaving the near-end speech. All signals are synthetic
and seeded; nothing here touches real audio hardware.
"""

import math


class NlmsAec:
    """Normalised least-mean-squares echo canceller.

    ``filter_len`` taps, step size ``mu`` in (0, 2), ``eps`` guards the
    normalisation against silence in the far-end signal.
    """

    def __init__(self, filter_len=256, mu=0.5, eps=1e-6):
        if filter_len < 1:
            raise ValueError("filter_len must be >= 1")
        if not 0.0 < mu < 2.0:
            raise ValueError("mu must be in (0, 2)")
        self.filter_len = filter_len
        self.mu = mu
        self.eps = eps
        self.weights = [0.0] * filter_len
        self._history = [0.0] * filter_len

    def process(self, mic_sample, far_sample):
        """One sample: returns the echo-cancelled (near-end) estimate."""
        self._history.insert(0, far_sample)
        self._history.pop()
        echo_estimate = sum(
            w * x for w, x in zip(self.weights, self._history)
        )
        error = mic_sample - echo_estimate
        norm = sum(x * x for x in self._history) + self.eps
        step = self.mu * error / norm
        self.weights = [w + step * x for w, x in zip(self.weights, self._history)]
        return error

    def process_block(self, mic, far):
        if len(mic) != len(far):
            raise ValueError("mic and far must be the same length")
        return [self.process(m, f) for m, f in zip(mic, far)]

    def converged_weights(self):
        return list(self.weights)


def apply_echo_path(far, path_taps):
    """Convolve the far-end signal with a fixed echo path (room impulse)."""
    out = []
    for i in range(len(far)):
        acc = 0.0
        for k, tap in enumerate(path_taps):
            j = i - k
            if j >= 0:
                acc += tap * far[j]
        out.append(acc)
    return out


def erle_db(echo_only, residual):
    """Echo Return Loss Enhancement: how much echo power the AEC removed.

    Compares the echo present in the mic signal against what remains
    after cancellation, over the same window. Returns dB; higher is better.
    """
    if len(echo_only) != len(residual):
        raise ValueError("signals must be the same length")
    p_echo = sum(x * x for x in echo_only) / max(len(echo_only), 1)
    p_res = sum(x * x for x in residual) / max(len(residual), 1)
    if p_res <= 0.0:
        return float("inf")
    if p_echo <= 0.0:
        return 0.0
    return 10.0 * math.log10(p_echo / p_res)
