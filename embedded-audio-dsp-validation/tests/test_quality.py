import math

from audio_dsp.quality import best_lag, quality_gate, snr_db, thd_db
from audio_dsp.signals import sine_wave, white_noise


def test_snr_clean_signal_is_high():
    sig = sine_wave(440, 8000, 0.1, amplitude=0.5)
    noise = white_noise(0.1, 8000, amplitude=0.01, seed=2)
    value = snr_db(sig, noise)
    assert value > 20.0


def test_snr_equal_power_is_zero_db():
    sig = [1.0, -1.0, 1.0, -1.0]
    assert abs(snr_db(sig, sig)) < 1e-9


def test_snr_no_noise_is_inf():
    assert snr_db([1.0, 2.0], [0.0, 0.0]) == float("inf")


def test_thd_pure_tone_is_very_low():
    # One period of 100 Hz in 100 samples at 10 kHz: bin 1 is fundamental.
    sig = sine_wave(100, 10000, 0.01, amplitude=0.5)
    assert len(sig) == 100
    value = thd_db(sig, fundamental_bin=1, harmonics=5)
    assert value < -60.0


def test_thd_with_harmonic_is_measurable():
    base = sine_wave(100, 10000, 0.01, amplitude=0.5)
    harm = sine_wave(200, 10000, 0.01, amplitude=0.05)
    sig = [a + b for a, b in zip(base, harm)]
    value = thd_db(sig, fundamental_bin=1, harmonics=5)
    # 0.05 / 0.5 = 0.1 -> -20 dB.
    assert abs(value - (-20.0)) < 1.0


def test_best_lag_finds_delay():
    ref = sine_wave(440, 8000, 0.1, amplitude=0.5)
    delayed = [0.0] * 12 + ref[:-12]
    assert best_lag(ref, delayed, max_lag=20) == 12


def test_best_lag_zero_for_aligned():
    ref = sine_wave(440, 8000, 0.1)
    assert best_lag(ref, list(ref), max_lag=10) == 0


def test_quality_gate_pass_and_fail():
    passed, failures = quality_gate(
        {"erle_db": 15.0, "clip": 0.0},
        {"erle_db": ("min", 10), "clip": ("max", 0.01)},
    )
    assert passed and failures == []
    passed, failures = quality_gate(
        {"erle_db": 5.0}, {"erle_db": ("min", 10), "missing": ("min", 1)}
    )
    assert not passed
    assert len(failures) == 2
