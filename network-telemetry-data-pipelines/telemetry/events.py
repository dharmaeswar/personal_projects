"""Synthetic network-device telemetry events.

Mirrors the Cisco Network Platform shape: a fleet of network devices
(routers/switches) reporting interface counters, latency, packet loss
and CPU every minute. All data is synthetic and seeded; nothing here
describes a real device, network, or production run.
"""
from __future__ import annotations

import random
from dataclasses import dataclass, field


@dataclass(frozen=True)
class TelemetryEvent:
    """One telemetry reading from one device interface."""

    event_id: str
    device_id: str
    interface: str
    event_time: int  # epoch seconds
    ingest_time: int  # epoch seconds (event_time + transit delay)
    bytes_in: int
    bytes_out: int
    packets_in: int
    packets_out: int
    errors: int
    drops: int
    latency_ms: float
    packet_loss_pct: float
    cpu_pct: float
    mem_pct: float


DEVICE_MODELS = ["ISR-4451", "ASR-1001X", "Catalyst-9300", "Nexus-9300"]


def generate_events(n: int = 5000, devices: int = 40, seed: int = 42,
                    start_ts: int = 1764288000) -> list[TelemetryEvent]:
    """Generate n synthetic telemetry events across `devices` devices.

    Plants a small number of bad rows (negative counters, missing
    interface, loss > 100) so the quality module has something to
    quarantine; callers can count on exactly 4 planted bad rows.
    """
    rng = random.Random(seed)
    events: list[TelemetryEvent] = []
    for i in range(n):
        dev = rng.randrange(devices)
        device_id = f"DEV-{dev:04d}"
        model = DEVICE_MODELS[dev % len(DEVICE_MODELS)]
        _ = model
        event_time = start_ts + rng.randrange(0, 7 * 86400)
        ingest_time = event_time + rng.randrange(0, 120)
        events.append(TelemetryEvent(
            event_id=f"evt-{i:06d}",
            device_id=device_id,
            interface=f"GigabitEthernet0/{rng.randrange(4)}",
            event_time=event_time,
            ingest_time=ingest_time,
            bytes_in=rng.randrange(1_000_000, 900_000_000),
            bytes_out=rng.randrange(1_000_000, 900_000_000),
            packets_in=rng.randrange(1_000, 800_000),
            packets_out=rng.randrange(1_000, 800_000),
            errors=rng.randrange(0, 50),
            drops=rng.randrange(0, 20),
            latency_ms=round(rng.uniform(0.5, 45.0), 2),
            packet_loss_pct=round(rng.uniform(0.0, 2.5), 3),
            cpu_pct=round(rng.uniform(5.0, 85.0), 1),
            mem_pct=round(rng.uniform(20.0, 90.0), 1),
        ))
    # Planted bad rows (deterministic, for quality checks).
    events.append(TelemetryEvent(
        event_id="evt-bad-1", device_id="DEV-0001", interface="GigabitEthernet0/0",
        event_time=start_ts, ingest_time=start_ts, bytes_in=-5, bytes_out=100,
        packets_in=10, packets_out=10, errors=0, drops=0,
        latency_ms=1.0, packet_loss_pct=0.0, cpu_pct=10.0, mem_pct=20.0))
    events.append(TelemetryEvent(
        event_id="evt-bad-2", device_id="DEV-0002", interface="",
        event_time=start_ts, ingest_time=start_ts, bytes_in=100, bytes_out=100,
        packets_in=10, packets_out=10, errors=0, drops=0,
        latency_ms=1.0, packet_loss_pct=0.0, cpu_pct=10.0, mem_pct=20.0))
    events.append(TelemetryEvent(
        event_id="evt-bad-3", device_id="DEV-0003", interface="GigabitEthernet0/1",
        event_time=start_ts, ingest_time=start_ts, bytes_in=100, bytes_out=100,
        packets_in=10, packets_out=10, errors=0, drops=0,
        latency_ms=1.0, packet_loss_pct=150.0, cpu_pct=10.0, mem_pct=20.0))
    events.append(TelemetryEvent(
        event_id="evt-bad-4", device_id="DEV-0004", interface="GigabitEthernet0/2",
        event_time=start_ts, ingest_time=start_ts, bytes_in=100, bytes_out=100,
        packets_in=10, packets_out=10, errors=0, drops=0,
        latency_ms=1.0, packet_loss_pct=0.0, cpu_pct=140.0, mem_pct=20.0))
    return events
