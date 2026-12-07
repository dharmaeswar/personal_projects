"""Embedded audio DSP validation toolkit."""

from .aec import NlmsAec, apply_echo_path, erle_db
from .filters import apply_fir, fir_lowpass, moving_average, one_pole_lowpass
from .pipeline import FrameBudget, run_all, run_scenario
from .quality import best_lag, quality_gate, snr_db, thd_db
from .resample import downsample, resample, upsample
from .signals import chirp, clipping_ratio, mix, peak, rms, sine_wave, white_noise

__all__ = [
    "NlmsAec",
    "apply_echo_path",
    "erle_db",
    "apply_fir",
    "fir_lowpass",
    "moving_average",
    "one_pole_lowpass",
    "FrameBudget",
    "run_all",
    "run_scenario",
    "best_lag",
    "quality_gate",
    "snr_db",
    "thd_db",
    "downsample",
    "resample",
    "upsample",
    "chirp",
    "clipping_ratio",
    "mix",
    "peak",
    "rms",
    "sine_wave",
    "white_noise",
]
