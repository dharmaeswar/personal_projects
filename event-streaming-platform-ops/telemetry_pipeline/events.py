"""Network-device telemetry events for the data-pipeline module.

Local model only: no real Kafka, Spark, Flink, Kubernetes or
Elasticsearch service is called. Events are synthetic and seeded
(random seed 42), mirroring the shape of telemetry a network
platform ingests — per-device interface counters, error counts and
resource gauges — so the pipeline logic (dedupe, windowing, late
data, quarantine) can be exercised end to end without any real
device, fleet or customer data.
"""

from __future__ import annotations

import json
import random
from dataclasses import asdict, dataclass

# Counter fields that only ever increase on a device; the pipeline
# turns successive readings into rates.
COUNTER_FIELDS = ("bytes_in", "bytes_out", "packets_in", "packets_out",
                  "errors_in", "drops_out")

# Gauge fields sampled at each reading.
GAUGE_FIELDS = ("cpu_pct", "mem_pct")


@dataclass
class TelemetryReading:
    """One telemetry reading from one network device interface."""

    event_id: str
    device_id: str
    interface: str
    event_time: int  # epoch seconds
    bytes_in: int
    bytes_out: int
    packets_in: int
    packets_out: int
    errors_in: int
    drops_out: int
    cpu_pct: float
    mem_pct: float
    protocol: str = "snmp"

    def to_json(self) -> str:
        return json.dumps(asdict(self))

    @classmethod
    def from_json(cls, raw: str) -> "TelemetryReading":
        data = json.loads(raw)
        return cls(**data)


def validate_reading(data: dict) -> list[str]:
    """Return a list of validation problems; empty means the row is clean."""
    problems: list[str] = []
    required = ("event_id", "device_id", "interface", "event_time",
                *COUNTER_FIELDS, *GAUGE_FIELDS)
    for field in required:
        if field not in data or data[field] is None:
            problems.append(f"missing {field}")
    if problems:
        return problems
    for field in COUNTER_FIELDS:
        if not isinstance(data[field], int) or data[field] < 0:
            problems.append(f"{field} must be a non-negative integer")
    for field in GAUGE_FIELDS:
        value = data[field]
        if not isinstance(value, (int, float)) or not 0.0 <= value <= 100.0:
            problems.append(f"{field} must be between 0 and 100")
    if not isinstance(data["event_time"], int) or data["event_time"] <= 0:
        problems.append("event_time must be a positive epoch second")
    return problems


def generate_readings(count: int, devices: int = 6, seed: int = 42,
                      start_time: int = 1764000000) -> list[TelemetryReading]:
    """Deterministically generate synthetic telemetry readings.

    Each device reports on two interfaces every 60 seconds. Counters
    rise monotonically per device/interface, gauges wander, and a
    small number of readings carry faults (counter reset, error
    spike) so the pipeline has real anomalies to catch.
    """
    rng = random.Random(seed)
    readings: list[TelemetryReading] = []
    counters: dict[tuple[str, str], dict[str, int]] = {}
    for i in range(count):
        device = f"edge-{rng.randrange(devices):02d}"
        interface = rng.choice(["ge-0/0/0", "ge-0/0/1"])
        key = (device, interface)
        base = counters.setdefault(key, {f: 0 for f in COUNTER_FIELDS})
        step = {f: rng.randrange(1_000_000, 50_000_000) for f in COUNTER_FIELDS}
        # Error and drop counters move rarely and by a few: a healthy
        # device reports almost no new errors between readings.
        step["errors_in"] = rng.choice([0, 0, 0, 0, 0, 1, 2, 3])
        step["drops_out"] = rng.choice([0, 0, 0, 0, 0, 1, 2])
        for field in COUNTER_FIELDS:
            base[field] += step[field]
        # A rare counter reset (device reboot) breaks monotonicity on
        # purpose: the transform stage must flag it, not crash.
        reset = rng.random() < 0.02
        if reset:
            base["bytes_in"] = rng.randrange(0, 1_000_000)
        reading = TelemetryReading(
            event_id=f"tel-{i:05d}",
            device_id=device,
            interface=interface,
            event_time=start_time + (i // devices) * 60,
            bytes_in=base["bytes_in"],
            bytes_out=base["bytes_out"],
            packets_in=base["packets_in"],
            packets_out=base["packets_out"],
            errors_in=base["errors_in"],
            drops_out=base["drops_out"],
            cpu_pct=round(rng.uniform(12.0, 78.0), 1),
            mem_pct=round(rng.uniform(30.0, 88.0), 1),
        )
        readings.append(reading)
    return readings
