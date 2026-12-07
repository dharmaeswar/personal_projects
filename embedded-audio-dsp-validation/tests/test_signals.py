import math

from audio_dsp.signals import (
    chirp,
    clipping_ratio,
    mix,
    peak,
    rms,
    sine_wave,
    white_noise,
)


def test_sine_wave_length_and_amplitude():
    sig = sine_wave(440, 48000, 0.01, amplitude=0.5)
    assert len(sig) == 480
    assert abs(peak(sig) - 0.5) < 1e-9
    assert abs(sig[0]) < 1e-9


def test_sine_wave_rms():
    sig = sine_wave(1000, 8000, 0.1, amplitude=1.0)
    assert abs(rms(sig) - 1.0 / math.sqrt(2)) < 0.01


def test_white_noise_seeded_and_bounded():
    a = white_noise(0.01, 8000, amplitude=0.3, seed=3)
    b = white_noise(0.01, 8000, amplitude=0.3, seed=3)
    c = white_noise(0.01, 8000, amplitude=0.3, seed=4)
    assert a == b
    assert a != c
    assert all(-0.3 <= x <= 0.3 for x in a)


def test_chirp_sweeps_frequency():
    sig = chirp(100, 1000, 8000, 0.1)
    assert len(sig) == 800
    # First quarter-period is slow, last quarter is fast: zero-crossing
    # density rises across the signal.
    def crossings(part):
        return sum(1 for i in range(1, len(part)) if part[i - 1] * part[i] < 0)

    assert crossings(sig[600:]) > crossings(sig[:200])


def test_mix_zero_pads_shorter():
    assert mix([1.0, 2.0], [10.0]) == [11.0, 2.0]
    assert mix([1.0], [10.0, 20.0], gain_b=0.5) == [6.0, 10.0]


def test_rms_and_peak_empty():
    assert rms([]) == 0.0
    assert peak([]) == 0.0


def test_clipping_ratio():
    assert clipping_ratio([0.1, -0.2, 0.5]) == 0.0
    assert clipping_ratio([1.0, 0.5, -1.0, 0.2]) == 0.5
