"""HIL test bench: scripted scenarios run against flight computer + ground.

A hardware-in-the-loop bench proves the vehicle software as a system: it
drives the flight computer through a scripted flight, injects a fault, and
checks the ground station catches exactly what the fault should cause —
and nothing else. Each scenario returns a pass/fail verdict with the
evidence (frame counts, alerts) so a failure is diagnosable, not just red.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .flight_computer import FaultConfig, FlightComputer
from .ground import GroundStation


@dataclass
class ScenarioResult:
    name: str
    passed: bool
    evidence: dict = field(default_factory=dict)
    failures: list = field(default_factory=list)


def _run(computer: FlightComputer, ticks: int, launch_at: int = 5) -> GroundStation:
    ground = GroundStation()
    for i in range(ticks):
        if i == launch_at:
            computer.launch()
        raw = computer.tick_once()
        if raw is not None:
            ground.ingest(raw)
    return ground


def _check(result: ScenarioResult, condition: bool, message: str) -> None:
    if not condition:
        result.passed = False
        result.failures.append(message)


def scenario_nominal_ascent() -> ScenarioResult:
    """Clean flight: 300 ticks, no faults. Every frame must arrive in
    sequence, CRC-clean, inside limits, and the mode must reach ASCENT."""
    result = ScenarioResult("nominal_ascent", True)
    ground = _run(FlightComputer(seed=42), ticks=300)
    report = ground.report
    result.evidence = report.summary()
    result.evidence["final_mode"] = ground.frames[-1].mode if ground.frames else None
    _check(result, report.received == 300, "expected 300 frames, got %d" % report.received)
    _check(result, report.clean, "expected a clean run, alerts: %s" % report.alerts[:3])
    _check(result, ground.frames[-1].mode == "ASCENT",
           "expected ASCENT, got %s" % ground.frames[-1].mode)
    return result


def scenario_sensor_dropout() -> ScenarioResult:
    """Every 10th frame dropped. The ground station must report exactly
    the sequence gaps the drops cause, and no CRC failures."""
    result = ScenarioResult("sensor_dropout", True)
    faults = FaultConfig(drop_every=10)
    ground = _run(FlightComputer(seed=7, faults=faults), ticks=205)
    report = ground.report
    result.evidence = report.summary()
    _check(result, report.received == 185, "expected 185 received, got %d" % report.received)
    _check(result, report.sequence_gaps == 20,
           "expected 20 gaps, got %d" % report.sequence_gaps)
    _check(result, report.crc_failures == 0, "unexpected CRC failures: %d" % report.crc_failures)
    return result


def scenario_crc_corruption() -> ScenarioResult:
    """Every 25th frame has a corrupted CRC. The ground station must reject
    exactly those frames and accept everything else."""
    result = ScenarioResult("crc_corruption", True)
    faults = FaultConfig(corrupt_every=25)
    ground = _run(FlightComputer(seed=11, faults=faults), ticks=205)
    report = ground.report
    result.evidence = report.summary()
    _check(result, report.crc_failures == 8, "expected 8 CRC failures, got %d" % report.crc_failures)
    _check(result, report.accepted == 197, "expected 197 accepted, got %d" % report.accepted)
    _check(result, report.sequence_gaps == 8,
           "expected 8 gaps from rejected frames, got %d" % report.sequence_gaps)
    return result


def scenario_valve_stuck() -> ScenarioResult:
    """Valve channel frozen at its prelaunch value (closed) through ascent.
    The flight computer must still emit frames; the bench catches the stuck
    valve by comparing the valve state against the flight mode."""
    result = ScenarioResult("valve_stuck", True)
    faults = FaultConfig(freeze_channel="valve_open")
    computer = FlightComputer(seed=3, faults=faults)
    ground = _run(computer, ticks=200)
    report = ground.report
    ascent_frames = [f for f in ground.frames if f.mode == "ASCENT"]
    stuck = [f for f in ascent_frames if f.channel("valve_open") == 0.0]
    result.evidence = report.summary()
    result.evidence["ascent_frames"] = len(ascent_frames)
    result.evidence["stuck_valve_frames"] = len(stuck)
    _check(result, len(ascent_frames) > 0, "no ASCENT frames seen")
    _check(result, len(stuck) == len(ascent_frames),
           "expected every ASCENT frame to show a stuck valve, got %d/%d"
           % (len(stuck), len(ascent_frames)))
    return result


def scenario_watchdog_timeout() -> ScenarioResult:
    """The tick loop stalls once. The watchdog must trip, and the stall must
    show up as a gap in the ground station's sequence."""
    result = ScenarioResult("watchdog_timeout", True)
    faults = FaultConfig(stall_ticks=5, stall_at_tick=10)
    computer = FlightComputer(seed=5, faults=faults)
    ground = _run(computer, ticks=100)
    report = ground.report
    result.evidence = report.summary()
    result.evidence["watchdog_tripped"] = computer.watchdog_tripped
    _check(result, computer.watchdog_tripped, "watchdog did not trip on stall")
    _check(result, report.sequence_gaps >= 1,
           "expected a sequence gap from the stall, got %d" % report.sequence_gaps)
    return result


SCENARIOS = (
    scenario_nominal_ascent,
    scenario_sensor_dropout,
    scenario_crc_corruption,
    scenario_valve_stuck,
    scenario_watchdog_timeout,
)


def run_all() -> list[ScenarioResult]:
    return [fn() for fn in SCENARIOS]
