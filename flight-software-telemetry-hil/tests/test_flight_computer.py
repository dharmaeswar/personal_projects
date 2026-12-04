from flight_telemetry.flight_computer import FaultConfig, FlightComputer
from flight_telemetry.frames import TelemetryFrame


def _frames(computer, n, launch_at=10**9):
    out = []
    for i in range(n):
        if i == launch_at:
            computer.launch()
        raw = computer.tick_once()
        if raw is not None:
            out.append(TelemetryFrame.decode(raw))
    return out


def test_starts_in_prelaunch():
    computer = FlightComputer(seed=1)
    assert computer.mode() == "PRELAUNCH"
    frames = _frames(computer, 3)
    assert all(f.mode == "PRELAUNCH" for f in frames)


def test_mode_transitions_after_launch():
    computer = FlightComputer(seed=1)
    frames = _frames(computer, 700, launch_at=0)
    modes = [f.mode for f in frames]
    assert modes[0] == "ASCENT"
    assert modes[598] == "ASCENT"  # tick 599, last tick before the COAST boundary
    assert modes[599] == "COAST"   # tick 600
    assert modes[-1] == "COAST"


def test_frames_are_sequential():
    frames = _frames(FlightComputer(seed=2), 50, launch_at=0)
    assert [f.seq for f in frames] == list(range(1, 51))
    assert [f.tick_ms for f in frames] == [i * 100 for i in range(1, 51)]


def test_ascent_accel_above_prelaunch():
    frames = _frames(FlightComputer(seed=2), 20, launch_at=0)
    assert frames[-1].channel("accel_z_g") > 2.0


def test_valve_open_only_in_ascent():
    frames = _frames(FlightComputer(seed=2), 700, launch_at=0)
    ascent = [f for f in frames if f.mode == "ASCENT"]
    coast = [f for f in frames if f.mode == "COAST"]
    assert all(f.channel("valve_open") == 1.0 for f in ascent)
    assert all(f.channel("valve_open") == 0.0 for f in coast)


def test_tank_pressure_falls_during_ascent():
    frames = _frames(FlightComputer(seed=2), 100, launch_at=0)
    assert frames[-1].channel("tank_pressure_psi") < frames[0].channel("tank_pressure_psi")


def test_deterministic_seed():
    a = _frames(FlightComputer(seed=9), 20, launch_at=0)
    b = _frames(FlightComputer(seed=9), 20, launch_at=0)
    assert [f.crc for f in a] == [f.crc for f in b]


def test_drop_fault_skips_frames():
    computer = FlightComputer(seed=2, faults=FaultConfig(drop_every=5))
    frames = _frames(computer, 20, launch_at=0)
    assert len(frames) == 16
    assert 5 not in [f.seq for f in frames]


def test_stall_trips_watchdog_and_loses_sequence():
    computer = FlightComputer(seed=2, faults=FaultConfig(stall_ticks=5, stall_at_tick=10))
    frames = _frames(computer, 30, launch_at=0)
    assert computer.watchdog_tripped is True
    seqs = [f.seq for f in frames]
    assert seqs[10] == 16  # five sequence numbers lost in the stall


def test_freeze_fault_holds_channel():
    computer = FlightComputer(seed=2, faults=FaultConfig(freeze_channel="temp_c"))
    frames = _frames(computer, 50, launch_at=0)
    temps = {f.channel("temp_c") for f in frames}
    assert len(temps) == 1
