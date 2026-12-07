import pytest

from audio_dsp.resample import downsample, resample, upsample
from audio_dsp.signals import sine_wave


def test_resample_same_rate_is_identity():
    sig = [0.1, 0.2, 0.3]
    assert resample(sig, 48000, 48000) == sig


def test_resample_down_length():
    sig = sine_wave(440, 48000, 0.1)
    out = resample(sig, 48000, 16000)
    assert len(out) == pytest.approx(1600, abs=1)


def test_resample_up_length():
    sig = sine_wave(440, 16000, 0.1)
    out = resample(sig, 16000, 48000)
    assert len(out) == pytest.approx(4800, abs=1)


def test_resample_empty_and_bad_rates():
    assert resample([], 48000, 16000) == []
    with pytest.raises(ValueError):
        resample([1.0], 0, 16000)


def test_downsample_factor_three():
    sig = list(range(12))
    assert downsample(sig, 3) == [0.0, 2.0, 5.0, 8.0]
    assert downsample(sig, 1) == sig
    with pytest.raises(ValueError):
        downsample(sig, 0)
    with pytest.raises(ValueError):
        downsample(sig, 2.5)


def test_upsample_round_trip_shape():
    sig = [0.0, 1.0, 0.0, -1.0]
    up = upsample(sig, 2)
    assert len(up) == 7
    assert up[0] == 0.0
    assert up[2] == 1.0
    assert up[4] == 0.0
    assert up[6] == -1.0
    assert up[1] == pytest.approx(0.5)
    with pytest.raises(ValueError):
        upsample(sig, 0)


def test_resample_preserves_tone_frequency():
    # A 440 Hz tone resampled 48k -> 16k still peaks near 440 Hz: check
    # the zero-crossing count over the same time window is unchanged.
    sig = sine_wave(440, 48000, 0.1)
    out = resample(sig, 48000, 16000)

    def crossings(s):
        return sum(1 for i in range(1, len(s)) if s[i - 1] * s[i] < 0)

    assert crossings(sig) == pytest.approx(crossings(out), abs=2)
