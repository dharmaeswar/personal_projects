import math

import pytest

from audio_dsp.filters import (
    apply_fir,
    fir_lowpass,
    moving_average,
    one_pole_lowpass,
)
from audio_dsp.signals import sine_wave


def test_fir_taps_sum_to_one():
    taps = fir_lowpass(65, 8000, 48000)
    assert len(taps) == 65
    assert abs(sum(taps) - 1.0) < 1e-9


def test_fir_rejects_bad_params():
    with pytest.raises(ValueError):
        fir_lowpass(64, 8000, 48000)
    with pytest.raises(ValueError):
        fir_lowpass(65, 30000, 48000)


def test_fir_passes_low_frequency():
    taps = fir_lowpass(65, 8000, 48000)
    low = sine_wave(1000, 48000, 0.1, amplitude=0.5)
    out = apply_fir(low, taps)
    steady = out[200:]
    assert max(abs(x) for x in steady) > 0.45


def test_fir_attenuates_high_frequency():
    taps = fir_lowpass(65, 8000, 48000)
    high = sine_wave(20000, 48000, 0.1, amplitude=0.5)
    out = apply_fir(high, taps)
    steady = out[200:]
    assert max(abs(x) for x in steady) < 0.05


def test_fir_dc_gain_is_one():
    taps = fir_lowpass(33, 4000, 16000)
    out = apply_fir([1.0] * 500, taps)
    assert abs(out[-1] - 1.0) < 1e-9


def test_one_pole_tracks_dc_and_rejects_alpha():
    out = one_pole_lowpass([1.0] * 200, alpha=0.1)
    assert abs(out[-1] - 1.0) < 1e-6
    with pytest.raises(ValueError):
        one_pole_lowpass([1.0], alpha=0.0)
    with pytest.raises(ValueError):
        one_pole_lowpass([1.0], alpha=1.5)


def test_moving_average_smooths_and_rejects():
    sig = [0.0, 0.0, 3.0, 0.0, 0.0]
    out = moving_average(sig, 3)
    assert out[2] == pytest.approx(1.0)
    assert out[4] == pytest.approx(1.0)
    with pytest.raises(ValueError):
        moving_average(sig, 0)
