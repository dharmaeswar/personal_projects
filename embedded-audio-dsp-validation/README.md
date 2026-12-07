# Embedded Audio DSP Validation Toolkit

A Python toolkit for validating embedded audio software the way a
CoreOS Audio team would: acoustic echo cancellation (AEC), FIR
filtering, sample-rate conversion, audio-quality metrics, and
per-frame real-time budgets on a wearable device (Specs-style glasses:
48 kHz capture, 128-sample frames, a 16 kHz voice path).

Built as the role project for a **Snap Inc. Software Engineer, Audio,
Level 4 (Specs CoreOS Audio, R0047695)** application, whose
description calls out exactly this work: audio software across
low-level embedded implementations, OS audio architecture, and audio
signal-processing technologies — AEC, audio quality, signal
processing, and audio-system integration on prototype and shipping
products.

All audio is synthetic and seeded. No real Specs hardware, SnapOS,
Qualcomm SDK, or Snap data is used. Standard library only at runtime
(pytest is the only dev dependency). The code is Python, not C/C++;
C++ depth on the author's record is studies-basis (BTech coursework),
stated plainly in the application notes.

## What it does

- **AEC** (`audio_dsp/aec.py`) — NLMS adaptive echo canceller
  (configurable taps and step size) plus a fixed echo-path model and
  the ERLE metric (echo return loss enhancement, dB of echo removed).
- **Filtering** (`audio_dsp/filters.py`) — Hamming-windowed sinc
  low-pass FIR design and direct convolution, a one-pole IIR
  low-pass, and a moving-average smoother.
- **Resampling** (`audio_dsp/resample.py`) — linear-interpolation
  resampling between rates, integer downsampling with a moving-average
  anti-alias prefilter, and integer upsampling.
- **Quality** (`audio_dsp/quality.py`) — SNR, total harmonic distortion
  (DFT-based), best-alignment lag by cross-correlation, and a
  pass/fail quality gate with min/max thresholds.
- **Frame budgets** (`audio_dsp/pipeline.py`) — run the AEC + FIR +
  48 kHz → 16 kHz chain on fixed-size frames and check every frame
  against its real-time period with a deterministic per-sample cost
  model; a frame overruns when its modelled cost exceeds the period.
  Each scenario reports ERLE, output SNR, clipping, frame cost /
  period / margin, and overruns.

## Run it

```bash
pip install -r requirements.txt   # pytest only; the library is stdlib-only
python -m pytest -q
python run_demo.py scenarios/specs-voice-call.json
```

## Demo results

Two seeded Specs voice-call scenarios (48 kHz, AEC + 65-tap 8 kHz
FIR + 48 kHz → 16 kHz downsample), both passing their gates:

| Scenario | ERLE | Output SNR | Frame cost / period | Overruns |
|---|---|---|---|---|
| specs-voice-call (128-sample frames) | 11.30 dB | 16.28 dB | 14.46 / 2666.67 µs | 0 of 188 |
| specs-quiet-room (256-sample frames) | 6.65 dB | 15.76 dB | 28.93 / 5333.33 µs | 0 of 94 |

The quiet-room gate is 5 dB, not 10 dB: its echo path is weaker
([0.5, 0.25, 0.1] vs [0.8, 0.4, 0.2, 0.1, 0.05]), so there is less
echo power to remove and the same near-end-driven adaptation floor
gives a lower ERLE. The honest limit is the near-end speech itself:
with no near-end signal the same canceller reaches 262.71 dB ERLE on
the seeded echo-only test (the filter converges to the 4-tap echo
path almost exactly); with a 440 Hz near-end tone present the
steady-state ERLE is 11.30 dB, because the tone acts as measurement
noise in the adaptation. A production AEC adds a double-talk
detector to freeze adaptation while the near end is speaking — that
is a known gap, not built here.

Filter check: a 65-tap 8 kHz low-pass passes a 1 kHz tone at 0.4991
peak (of 0.5 amplitude) and suppresses a 20 kHz tone below 0.0001
peak. THD of a pure tone is below −60 dB.

## Tests

44 pytest tests, all passing (`python -m pytest -q`): signals,
FIR filtering, NLMS AEC (echo cancellation, near-end preservation,
silence, bad parameters), resampling (length, round-trip tone,
anti-alias downsampling), quality metrics (SNR, THD, lag, gates),
and the full pipeline (pass, frame-overrun failure, strict-gate
failure, scenario loading).
