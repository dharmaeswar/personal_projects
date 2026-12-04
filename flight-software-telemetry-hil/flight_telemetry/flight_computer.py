"""Flight computer: deterministic fixed-rate tick, mode machine, watchdog.

This is a *model* of flight software, not flight software: it runs in plain
Python on synthetic, seeded sensor values so the whole path is testable
offline. It models the behaviours the real system must get right:

- one telemetry frame per tick at a fixed 10 Hz rate;
- a mode state machine (PRELAUNCH -> ASCENT -> COAST -> DESCENT);
- a watchdog that trips if the tick loop stalls past its deadline;
- fault injection (dropped frames, frozen channel, corrupted CRC) so the
  ground station and the HIL bench have something real to catch.
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass, field

from .frames import CHANNELS, MODES, TelemetryFrame

TICK_MS = 100  # 10 Hz
WATCHDOG_LIMIT_MS = 250  # trip if a tick is later than this after the last

# Mode transitions, by elapsed ticks since launch (t=0 is liftoff).
MODE_SCHEDULE = ((0, "ASCENT"), (600, "COAST"), (1200, "DESCENT"))


@dataclass
class FaultConfig:
    drop_every: int = 0       # drop every Nth frame (0 = never)
    freeze_channel: str = ""  # hold this channel at its prelaunch value
    corrupt_every: int = 0    # corrupt the CRC of every Nth frame (0 = never)
    stall_ticks: int = 0       # ticks to stall the loop once (watchdog trip)
    stall_at_tick: int = 0    # tick count at which the stall fires (0 = first tick)


@dataclass
class FlightComputer:
    seed: int = 42
    faults: FaultConfig = field(default_factory=FaultConfig)
    tick: int = 0
    seq: int = 0
    launched: bool = False
    watchdog_tripped: bool = False
    _rng: random.Random = field(init=False, repr=False)
    _frozen: dict = field(default_factory=dict, repr=False)
    _stall_done: bool = field(default=False, repr=False)

    def __post_init__(self) -> None:
        self._rng = random.Random(self.seed)

    # -- state machine -------------------------------------------------
    def mode(self) -> str:
        if not self.launched:
            return "PRELAUNCH"
        elapsed = self.tick
        current = "ASCENT"
        for at_tick, mode in MODE_SCHEDULE:
            if elapsed >= at_tick:
                current = mode
        return current

    def launch(self) -> None:
        self.launched = True

    # -- sensor model --------------------------------------------------
    def _channels(self) -> dict:
        rng = self._rng
        t = self.tick
        mode = self.mode()
        if mode == "PRELAUNCH":
            base = {"accel_x_g": 0.0, "accel_y_g": 0.0, "accel_z_g": 1.0,
                    "gyro_x_dps": 0.0, "tank_pressure_psi": 3200.0,
                    "temp_c": 21.0, "valve_open": 0.0}
        elif mode == "ASCENT":
            base = {"accel_x_g": 0.0, "accel_y_g": 0.0,
                    "accel_z_g": 2.5 + 0.4 * math.sin(t / 25.0),
                    "gyro_x_dps": 2.0 * math.sin(t / 40.0),
                    "tank_pressure_psi": 3200.0 - 1.2 * t,
                    "temp_c": 21.0 + 0.02 * t, "valve_open": 1.0}
        elif mode == "COAST":
            base = {"accel_x_g": 0.0, "accel_y_g": 0.0, "accel_z_g": 0.0,
                    "gyro_x_dps": 0.5 * math.sin(t / 60.0),
                    "tank_pressure_psi": 3200.0 - 1.2 * 600,
                    "temp_c": 21.0 + 0.02 * 600, "valve_open": 0.0}
        else:  # DESCENT
            base = {"accel_x_g": 0.0, "accel_y_g": 0.0, "accel_z_g": -0.8,
                    "gyro_x_dps": 1.0 * math.sin(t / 50.0),
                    "tank_pressure_psi": 3200.0 - 1.2 * 600,
                    "temp_c": 21.0 + 0.02 * 600, "valve_open": 0.0}
        channels = {name: base[name] + rng.uniform(-0.02, 0.02) * abs(base[name] or 1.0)
                    for name in CHANNELS}
        channels["valve_open"] = base["valve_open"]
        if self.faults.freeze_channel:
            name = self.faults.freeze_channel
            if name not in self._frozen:
                self._frozen[name] = channels[name]
            channels[name] = self._frozen[name]
        return channels

    # -- tick ----------------------------------------------------------
    def tick_once(self, now_ms: int | None = None) -> bytes | None:
        """Advance one tick and return the frame's wire bytes, or None if
        the frame was dropped by fault injection. A stalled tick trips the
        watchdog instead of emitting a frame."""
        if self.faults.stall_ticks and not self._stall_done and self.tick >= self.faults.stall_at_tick:
            self._stall_done = True
            self.watchdog_tripped = True
            self.tick += self.faults.stall_ticks
            self.seq += self.faults.stall_ticks  # frames generated but lost in the stall
            return None
        self.tick += 1
        self.seq += 1
        if self.faults.drop_every and self.seq % self.faults.drop_every == 0:
            return None
        frame = TelemetryFrame(
            seq=self.seq,
            tick_ms=self.tick * TICK_MS,
            mode=self.mode(),
            channels=self._channels(),
        )
        raw = frame.encode()
        if self.faults.corrupt_every and self.seq % self.faults.corrupt_every == 0:
            raw = raw[:2] + bytes([raw[2] ^ 0xFF]) + raw[3:]
        return raw
