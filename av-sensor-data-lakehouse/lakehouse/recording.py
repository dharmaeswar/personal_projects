"""Synthetic multimodal sensor recordings for AV Labs data infrastructure.

A recording is one vehicle's drive: camera frames, lidar point clouds,
radar returns, IMU samples, GNSS fixes and vehicle telemetry, each on its
own rate and clock. Everything is synthetic and seeded — no real vehicle,
sensor or driving data is used, and nothing here describes a real Uber
system. The generator exists so the ingest, layout and batch-compute
modules have realistic-shaped data to work on.
"""
from __future__ import annotations

import random
from dataclasses import dataclass, field

# Samples per second per sensor, mirroring the rates an AV stack records.
SENSOR_RATES_HZ = {
    "camera": 30,
    "lidar": 10,
    "radar": 20,
    "imu": 200,
    "gnss": 1,
    "telemetry": 10,
}
# Typical payload size per sample, in bytes (order-of-magnitude model).
SENSOR_BYTES_PER_SAMPLE = {
    "camera": 250_000,   # compressed frame
    "lidar": 120_000,    # point cloud frame
    "radar": 4_000,
    "imu": 48,
    "gnss": 64,
    "telemetry": 128,
}
SENSORS = tuple(SENSOR_RATES_HZ)


@dataclass
class SensorStream:
    """One sensor's samples inside a recording."""

    sensor: str
    samples: list  # list of (timestamp_s, size_bytes, payload dict)
    dropped: int = 0

    @property
    def count(self) -> int:
        return len(self.samples)

    @property
    def bytes_total(self) -> int:
        return sum(size for _, size, _ in self.samples)

    @property
    def time_range(self) -> tuple:
        if not self.samples:
            return (None, None)
        return (self.samples[0][0], self.samples[-1][0])


@dataclass
class Recording:
    """One vehicle's drive, as a set of per-sensor streams."""

    recording_id: str
    vehicle_id: str
    date: str  # YYYY-MM-DD partition key
    start_epoch: int
    duration_s: int
    streams: dict = field(default_factory=dict)  # sensor -> SensorStream

    @property
    def total_samples(self) -> int:
        return sum(s.count for s in self.streams.values())

    @property
    def total_bytes(self) -> int:
        return sum(s.bytes_total for s in self.streams.values())

    def stream(self, sensor: str) -> SensorStream:
        return self.streams[sensor]


def generate_recording(recording_id: str, vehicle_id: str, date: str,
                       start_epoch: int, duration_s: int, seed: int = 42,
                       drop_rate: float = 0.005) -> Recording:
    """Generate a deterministic synthetic recording.

    Timestamps advance at each sensor's rate from ``start_epoch``; a small
    seeded fraction of samples is dropped to model loss under load.
    """
    rng = random.Random(seed)
    streams: dict = {}
    for sensor in SENSORS:
        rate = SENSOR_RATES_HZ[sensor]
        n = int(rate * duration_s)
        size = SENSOR_BYTES_PER_SAMPLE[sensor]
        samples = []
        dropped = 0
        for i in range(n):
            if rng.random() < drop_rate:
                dropped += 1
                continue
            ts = start_epoch + i / rate
            payload = _payload(sensor, rng)
            samples.append((round(ts, 3), size, payload))
        streams[sensor] = SensorStream(sensor=sensor, samples=samples,
                                       dropped=dropped)
    return Recording(recording_id=recording_id, vehicle_id=vehicle_id,
                     date=date, start_epoch=start_epoch,
                     duration_s=duration_s, streams=streams)


def _payload(sensor: str, rng: random.Random) -> dict:
    if sensor == "camera":
        return {"frame": rng.randint(0, 10**6), "exposure_ms": round(rng.uniform(1, 20), 2)}
    if sensor == "lidar":
        return {"points": rng.randint(80_000, 130_000), "returns": rng.randint(1, 3)}
    if sensor == "radar":
        return {"targets": rng.randint(0, 64), "range_m": round(rng.uniform(5, 250), 1)}
    if sensor == "imu":
        return {"ax": round(rng.uniform(-3, 3), 3), "ay": round(rng.uniform(-3, 3), 3),
                "gz": round(rng.uniform(-1, 1), 3)}
    if sensor == "gnss":
        return {"lat": round(37.4 + rng.uniform(-0.01, 0.01), 6),
                "lon": round(-122.0 + rng.uniform(-0.01, 0.01), 6),
                "fix": rng.choice(["rtk", "float", "single"])}
    return {"speed_kph": round(rng.uniform(0, 120), 1),
            "steer_deg": round(rng.uniform(-30, 30), 1)}
