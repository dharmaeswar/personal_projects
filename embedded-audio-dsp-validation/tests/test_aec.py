import math

import pytest

from audio_dsp.aec import NlmsAec, apply_echo_path, erle_db
from audio_dsp.signals import sine_wave, white_noise


def test_aec_rejects_bad_params():
    with pytest.raises(ValueError):
        NlmsAec(filter_len=0)
    with pytest.raises(ValueError):
        NlmsAec(mu=0.0)
    with pytest.raises(ValueError):
        NlmsAec(mu=2.0)


def test_aec_silence_stays_silent():
    aec = NlmsAec(filter_len=32, mu=0.5)
    out = aec.process_block([0.0] * 100, [0.0] * 100)
    assert all(x == 0.0 for x in out)


def test_aec_mismatched_lengths_rejected():
    aec = NlmsAec(filter_len=32)
    with pytest.raises(ValueError):
        aec.process_block([0.0] * 10, [0.0] * 9)


def test_aec_cancels_echo():
    # Far-end white noise through a short echo path; mic = echo only.
    fs = 16000
    far = white_noise(0.5, fs, amplitude=0.3, seed=5)
    echo_path = [0.8, 0.4, 0.2, 0.1]
    echo = apply_echo_path(far, echo_path)
    aec = NlmsAec(filter_len=64, mu=0.5)
    cancelled = aec.process_block(echo, far)
    half = len(echo) // 2
    value = erle_db(echo[half:], cancelled[half:])
    assert value > 10.0  # at least 10 dB of echo removed after convergence


def test_aec_preserves_near_end():
    fs = 16000
    near = sine_wave(440, fs, 0.5, amplitude=0.4)
    far = white_noise(0.5, fs, amplitude=0.3, seed=9)
    echo = apply_echo_path(far, [0.8, 0.4, 0.2])
    mic = [n + e for n, e in zip(near, echo)]
    aec = NlmsAec(filter_len=32, mu=0.05)
    cancelled = aec.process_block(mic, far)
    half = len(mic) // 2
    # Output in the second half should still carry the near-end tone.
    from audio_dsp.signals import rms

    assert rms(cancelled[half:]) > 0.2
    # ...and the residual echo should be well below the echo itself.
    residual = [c - n for c, n in zip(cancelled[half:], near[half:])]
    assert erle_db(echo[half:], residual) > 10.0


def test_erle_rejects_mismatched_lengths():
    with pytest.raises(ValueError):
        erle_db([1.0], [1.0, 2.0])


def test_erle_zero_echo_is_zero():
    assert erle_db([0.0] * 10, [0.1] * 10) == 0.0


def test_apply_echo_path_is_delayed_scaled_copy():
    out = apply_echo_path([1.0, 0.0, 0.0], [0.5, 0.25])
    assert out == [0.5, 0.25, 0.0]
