"""Synthetic multi-sensor acquisition.

Each sensor samples at its own rate on its own clock. A frame's
``sensor_ts`` is what the sensor reports; ``true_ts`` is the reference
(vehicle) clock time the sample was actually taken at. The difference
is the sensor's clock offset plus drift plus per-frame jitter, and a
small fraction of frames are dropped, the way a real acquisition
pipeline loses frames under load.
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass, field


@dataclass(frozen=True)
class SensorConfig:
    """One sensor's acquisition behaviour."""

    name: str
    rate_hz: float
    offset_ms: float = 0.0  # constant clock offset vs the reference clock
    drift_ppm: float = 0.0  # clock drift, parts per million
    jitter_ms: float = 0.0  # per-frame timestamp jitter (std dev)
    drop_rate: float = 0.0  # fraction of frames dropped (0..1)


@dataclass(frozen=True)
class Frame:
    """One acquired sensor frame."""

    sensor: str
    seq: int
    sensor_ts: float  # seconds, as reported by the sensor clock
    true_ts: float  # seconds, on the reference clock
    value: float  # synthetic sample payload (e.g. a measurement)


@dataclass
class SensorStream:
    """All frames acquired from one sensor over a capture window."""

    config: SensorConfig
    frames: list[Frame] = field(default_factory=list)

    @property
    def expected_frames(self) -> int:
        """Frames the sensor should have produced in the window."""
        return self._expected

    _expected: int = 0

    @property
    def dropped(self) -> int:
        return self._expected - len(self.frames)

    @property
    def drop_rate_observed(self) -> float:
        if self._expected == 0:
            return 0.0
        return self.dropped / self._expected


def _sample_value(sensor: str, t: float, rng: random.Random) -> float:
    """A smooth synthetic signal per sensor, so alignment is checkable."""
    if sensor == "imu":
        return math.sin(2 * math.pi * 2.0 * t) + 0.1 * rng.gauss(0, 1)
    if sensor == "gps":
        return 10.0 * t + 0.05 * rng.gauss(0, 1)
    if sensor == "camera":
        return math.sin(2 * math.pi * 0.5 * t) + 0.1 * rng.gauss(0, 1)
    if sensor == "radar":
        return 5.0 * math.cos(2 * math.pi * 1.0 * t) + 0.1 * rng.gauss(0, 1)
    # lidar
    return 20.0 + 2.0 * math.sin(2 * math.pi * 0.25 * t) + 0.1 * rng.gauss(0, 1)


def acquire(config: SensorConfig, duration_s: float, seed: int = 42) -> SensorStream:
    """Acquire one sensor's stream over ``duration_s`` seconds.

    Frames are generated on the reference timeline, then stamped with
    the sensor clock: ``sensor_ts = true_ts + offset + drift * t + jitter``.
    """
    if duration_s <= 0:
        raise ValueError("duration_s must be positive")
    if not 0.0 <= config.drop_rate < 1.0:
        raise ValueError("drop_rate must be in [0, 1)")
    rng = random.Random(seed)
    period = 1.0 / config.rate_hz
    expected = int(duration_s * config.rate_hz)
    frames: list[Frame] = []
    for seq in range(expected):
        true_ts = seq * period
        if rng.random() < config.drop_rate:
            continue
        offset_s = config.offset_ms / 1000.0
        drift_s = (config.drift_ppm / 1_000_000.0) * true_ts
        jitter_s = rng.gauss(0, config.jitter_ms / 1000.0) if config.jitter_ms else 0.0
        sensor_ts = true_ts + offset_s + drift_s + jitter_s
        frames.append(
            Frame(
                sensor=config.name,
                seq=seq,
                sensor_ts=sensor_ts,
                true_ts=true_ts,
                value=_sample_value(config.name, true_ts, rng),
            )
        )
    stream = SensorStream(config=config, frames=frames)
    stream._expected = expected
    return stream


def acquire_all(configs: list[SensorConfig], duration_s: float, seed: int = 42) -> dict[str, SensorStream]:
    """Acquire every configured sensor over the same window."""
    return {c.name: acquire(c, duration_s, seed=seed + i) for i, c in enumerate(configs)}


# Default ADAS sensor set, mirroring the Qualcomm JD: IMU, GPS, camera,
# radar and LiDAR, each with a realistic rate and a distinct clock error.
DEFAULT_SENSORS = [
    SensorConfig("imu", rate_hz=200.0, offset_ms=3.2, drift_ppm=120.0, jitter_ms=0.4, drop_rate=0.001),
    SensorConfig("gps", rate_hz=10.0, offset_ms=-8.5, drift_ppm=40.0, jitter_ms=1.5, drop_rate=0.002),
    SensorConfig("camera", rate_hz=30.0, offset_ms=12.0, drift_ppm=90.0, jitter_ms=1.0, drop_rate=0.005),
    SensorConfig("radar", rate_hz=20.0, offset_ms=-4.7, drift_ppm=60.0, jitter_ms=0.8, drop_rate=0.003),
    SensorConfig("lidar", rate_hz=10.0, offset_ms=6.1, drift_ppm=75.0, jitter_ms=1.2, drop_rate=0.004),
]
