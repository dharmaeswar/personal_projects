"""Embedded frame-budget pipeline: run the AEC + filter + resample chain
on fixed-size audio frames the way an embedded audio framework would,
and check every frame against its real-time budget.

Frame model: ``frame_size`` samples at ``sample_rate`` gives a frame
period of ``frame_size / sample_rate`` seconds. Each DSP stage declares
a deterministic per-sample cost in nanoseconds (the shape of a
cycle-count budget on a real DSP); a frame overruns when its total
modelled cost exceeds the frame period. The pipeline also validates
audio quality (AEC ERLE, output SNR, clipping) per scenario.
"""

import json
import math

from .aec import NlmsAec, apply_echo_path, erle_db
from .filters import fir_lowpass, apply_fir
from .quality import quality_gate, snr_db
from .resample import downsample
from .signals import clipping_ratio, rms, sine_wave, white_noise


class FrameBudget:
    """Real-time budget for one audio frame."""

    def __init__(self, frame_size, sample_rate):
        if frame_size < 1 or sample_rate <= 0:
            raise ValueError("frame_size and sample_rate must be positive")
        self.frame_size = frame_size
        self.sample_rate = sample_rate

    @property
    def frame_period_us(self):
        return 1_000_000.0 * self.frame_size / self.sample_rate

    def check(self, cost_us):
        """(fits, margin_us): margin is positive when the frame fits."""
        return cost_us <= self.frame_period_us, self.frame_period_us - cost_us


def run_scenario(scenario):
    """Run one seeded validation scenario; returns a JSON-able report.

    Scenario keys: name, sample_rate, frame_size, duration_s, near_freq_hz,
    far_seed, echo_path (list of taps), fir_taps, fir_cutoff_hz,
    aec_filter_len, aec_mu, stage_cost_ns_per_sample (dict), thresholds.
    """
    fs = scenario["sample_rate"]
    frame_size = scenario["frame_size"]
    duration = scenario["duration_s"]

    near = sine_wave(scenario["near_freq_hz"], fs, duration, amplitude=0.4)
    far = white_noise(duration, fs, amplitude=0.3, seed=scenario["far_seed"])
    echo = apply_echo_path(far, scenario["echo_path"])
    mic = [n + e for n, e in zip(near, echo)]

    aec = NlmsAec(
        filter_len=scenario["aec_filter_len"], mu=scenario["aec_mu"]
    )
    cancelled = aec.process_block(mic, far)

    taps = fir_lowpass(scenario["fir_taps"], scenario["fir_cutoff_hz"], fs)
    filtered = apply_fir(cancelled, taps)
    down = downsample(filtered, 3)  # 48 kHz -> 16 kHz voice path

    # Quality measured on the second half, after the AEC has converged.
    half = len(mic) // 2
    # Residual echo = cancelled output minus the near-end tone.
    residual = [c - n for c, n in zip(cancelled[half:], near[half:])]
    erle = erle_db(echo[half:], residual)
    out_snr = snr_db(near[half:], residual)
    clip = clipping_ratio(filtered)

    # Frame-budget check with the deterministic per-sample cost model.
    budget = FrameBudget(frame_size, fs)
    per_sample_ns = sum(scenario["stage_cost_ns_per_sample"].values())
    frame_cost_us = frame_size * per_sample_ns / 1000.0
    fits, margin_us = budget.check(frame_cost_us)
    n_frames = math.ceil(len(mic) / frame_size)

    metrics = {
        "erle_db": round(erle, 2),
        "output_snr_db": round(out_snr, 2),
        "clipping_ratio": round(clip, 4),
        "frame_cost_us": round(frame_cost_us, 2),
        "frame_period_us": round(budget.frame_period_us, 2),
        "frame_margin_us": round(margin_us, 2),
        "frames": n_frames,
        "overruns": 0 if fits else n_frames,
        "output_rms": round(rms(down), 4),
        "downsampled_rate_hz": fs // 3,
    }
    passed, failures = quality_gate(metrics, scenario["thresholds"])
    if not fits:
        passed = False
        failures.append(f"frame budget: cost {frame_cost_us:.2f} us > period {budget.frame_period_us:.2f} us")
    return {
        "scenario": scenario["name"],
        "sample_rate_hz": fs,
        "frame_size": frame_size,
        "passed": passed,
        "failures": failures,
        "metrics": metrics,
    }


def run_all(scenarios):
    reports = [run_scenario(s) for s in scenarios]
    return {
        "scenarios": reports,
        "passed": sum(1 for r in reports if r["passed"]),
        "total": len(reports),
    }


def load_scenarios(path):
    with open(path, "r", encoding="utf-8") as fh:
        return json.load(fh)
