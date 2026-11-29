"""Multi-sensor acquisition, time synchronisation and benchmarking.

Models the core of an ADAS data-acquisition stack: several sensors
(IMU, GPS, camera, radar, LiDAR) each run on their own clock, so every
frame carries a sensor timestamp that is offset from, and drifts
against, the vehicle reference clock. This package generates synthetic
multi-sensor streams, estimates and corrects each sensor's clock
offset from shared sync pulses, aligns samples onto one common
timeline, and benchmarks the whole pipeline (throughput, latency,
drop rate, sync error before/after correction).

All data is synthetic and seeded. No real vehicle, sensor, or driving
data is used, and nothing here describes a real Qualcomm system.
"""

from .acquisition import Frame, SensorConfig, SensorStream, acquire
from .sync import SyncResult, align_to_reference, estimate_offsets
from .benchmark import BenchmarkResult, benchmark

__all__ = [
    "Frame",
    "SensorConfig",
    "SensorStream",
    "SyncResult",
    "BenchmarkResult",
    "acquire",
    "align_to_reference",
    "benchmark",
    "estimate_offsets",
]
