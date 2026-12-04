# Flight Software Telemetry + HIL Bench

A portfolio project for the **Relativity Space — Software Engineer I
(Mission Software)** application (Greenhouse 8969954002 / R-20774, Long
Beach, CA). It models the core of the role's work across the Mission
Software teams the posting names: Flight Software (software on the flight
computers), Ground Software (the software behind ground systems and launch
operations), Vehicle Systems Integration (hardware-in-the-loop test benches),
and TRADE (the automation that tests, releases, and deploys vehicle
software) — in plain Python, so the whole path is testable offline.

**Honest scope:** this is a Python *model* of flight-software telemetry
and a HIL test bench. It is NOT real flight code, NOT C/C++, NOT a
real-time system, and NOT a real HIL rig: there is no hardware, no real
sensors, and no real vehicle. All telemetry is synthetic and seeded.
Nothing here describes a real Relativity system. C/C++ and real-time
embedded work are gaps on the author's record and are not claimed here.

## Problem statement

A launch vehicle's flight computer emits telemetry at a fixed rate, and the
ground station must trust what it receives:

- every frame must arrive in sequence, with a valid checksum, inside its
  channel limits — a dropped, corrupted, or out-of-range frame is a fault,
  not noise;
- the flight computer must move through its flight modes on schedule and
  trip its watchdog if the tick loop stalls;
- before any software ships, a HIL bench must prove the system end to end
  under scripted faults, and the release gate must block on any failure.

## What it does

1. **Frames** (`flight_telemetry/frames.py`) — a telemetry frame (sequence,
   tick timestamp, flight mode, 7 sensor channels) with a CRC-16/CCITT
   checksum over a canonical payload. Encode/decode is strict: a bad CRC,
   an unknown mode, or a truncated frame is rejected with an error.
2. **Flight computer** (`flight_telemetry/flight_computer.py`) — a
   deterministic 10 Hz tick loop with a mode state machine (PRELAUNCH →
   ASCENT → COAST → DESCENT), a seeded sensor model (acceleration, tank
   pressure, temperature, valve state), a watchdog that trips on a stalled
   tick, and fault injection: dropped frames, a frozen channel, corrupted
   CRCs.
3. **Ground station** (`flight_telemetry/ground.py`) — ingests wire frames
   and validates them in order: CRC, sequence contiguity (gaps and
   duplicates), then per-channel limits. Every failure is counted and
   alerted, never silently dropped; a run report states received /
   accepted / CRC failures / gaps / duplicates / limit violations.
4. **HIL bench** (`flight_telemetry/hil.py`) — five scripted scenarios run
   against the flight computer + ground station: nominal ascent (300 clean
   frames), sensor dropout (every 10th frame dropped → exactly 20 gaps),
   CRC corruption (every 25th frame → exactly 8 rejections), a stuck valve
   (frozen closed through ascent, caught by mode-vs-state comparison), and
   a watchdog timeout (stall trips the watchdog and leaves a sequence gap).
5. **Release gate** (`flight_telemetry/release.py`) — TRADE-flavoured: runs
   the whole HIL bench and returns one verdict, PASS only if every scenario
   passes; a failed scenario blocks the release and names itself.

## Run it

```bash
python3 -m pytest tests/ -q          # 31 tests
python3 run_demo.py                  # scripted 300-tick flight + ground report
python3 -m flight_telemetry.cli hil  # all five HIL scenarios
python3 -m flight_telemetry.cli release --version 0.1.0
```

## Seeded run

- Demo flight (300 ticks): 300 frames received, 300 accepted, 0 CRC
  failures, 0 gaps, 0 limit violations — clean run, final mode ASCENT.
- HIL bench: 5/5 scenarios pass. Sensor dropout: 185 received, 20 gaps,
  0 CRC failures. CRC corruption: 8 CRC failures, 197 accepted, 8 gaps.
  Valve stuck: every ASCENT frame shows the valve closed. Watchdog: trips
  on the stall, 1 sequence gap.
- Release gate: version 0.1.0, verdict PASS, 5/5 scenarios passed.
