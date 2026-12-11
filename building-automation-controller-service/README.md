# Building Automation Controller Service

A full-stack-style service for Building Automation Systems (BAS): it runs
the control loop for HVAC zone controllers, ingests controller telemetry,
detects software / hardware / firmware interaction faults, and serves zone
status, alarms, and a daily report for the facilities team.

Built as a portfolio project for a Senior Software Engineer, Building
Automation Systems application (full-stack development, BAS controllers,
TDD, Agile, software/hardware/firmware debugging). All zones, readings,
and firmware versions are synthetic and seeded; nothing here describes a
real building, controller, or customer site.

## Problem statement

A building has dozens of HVAC zones, each with a controller that reports
temperature, humidity, CO2, and damper position and accepts heating,
cooling, and damper commands. The facilities team needs one service that
keeps every zone on setpoint, rejects bad sensor data before it drives a
bad command, and flags the faults that matter — a stuck sensor, a damper
that ignores its command, a controller that stops reporting — with a
plain-language reason so a technician knows what to check first.

## What it does

- **Control loop** (`bas_controller/controllers.py`) — per-zone setpoint
  schedules with occupied/unoccupied setback, a deadband around the
  setpoint, and damper commands proportional to temperature error
  (capped at 100%). Every command is recorded so fault checks can compare
  commanded vs. reported damper position.
- **Telemetry** (`bas_controller/telemetry.py`) — range-validated
  ingestion of controller readings into SQLite (temperature, humidity,
  CO2, damper position, firmware version); bad readings are rejected
  with a reason, and batch ingestion counts stored vs. rejected rows.
- **Alarms** (`bas_controller/alarms.py`) — TDD-style fault detection:
  stuck sensor, zone out of band, damper not responding to its command,
  high CO2, and comms loss (no reading for 15+ minutes), each with a
  severity and a plain-language diagnostic message.
- **Service API** (`bas_controller/service.py`) — `ingest_reading`
  (validate → store → control cycle → alarm checks in one call),
  `zone_status` for the operator dashboard, `open_alarms`, and a daily
  report roll-up. Shaped like the REST endpoints a Java/Spring front end
  would call (GET /zones/{id}, POST /readings, GET /alarms).

## Layout

```
bas_controller/
  controllers.py   zone setpoints, occupancy setback, control loop
  telemetry.py     validated ingestion + SQLite store
  alarms.py        stuck sensor / out-of-band / damper / CO2 / comms-loss checks
  service.py       service layer: ingest -> control cycle -> alarms -> report
data/
  zones.json             5 seeded zones (lobby, office, conference, server room, warehouse)
  telemetry_seed.json    6 seeded readings (incl. a high-CO2 zone and a stuck damper)
run_demo.py          end-to-end run: ingest seed -> control cycles -> daily report
tests/               27 pytest tests (TDD: control loop, telemetry, alarms, service)
```

## Run it

```bash
python3 run_demo.py
PYTHONPATH=$HOME/.local/lib/python3.12/site-packages python3 -m pytest -q
```

The demo ingests the seeded readings, prints each zone's command, and
prints the daily report (5 zones configured, 1 warning alarm for high
CO2 in the open office, 1 critical alarm for the warehouse damper not
responding to its command).

## How it maps to the role

- Full-stack service design: service layer, validated ingestion, operator
  status and reporting — the same shape as the BAS controller software in
  the job description.
- Test-driven development: 27 pytest tests written around the control
  loop, validation rules, and fault checks; the demo fails loudly if a
  quality gate (bad reading, alarm) is missed.
- Software / hardware / firmware debugging: the damper-response and
  comms-loss checks exist to diagnose exactly the actuator and firmware
  interaction faults the role calls out, with the controller firmware
  version carried on every reading and alarm.
```

## Design notes

- Control decisions are pure functions of (setpoint, measured temp,
  occupancy), so the loop is unit-testable without hardware.
- Telemetry validation happens before storage, so a bad sensor reading
  can never drive a bad command or a false alarm.
- The project is Python (Dharma's primary language); the service layer
  mirrors the REST shape of the Java/Spring Boot APIs on his resume.

## Environmental monitoring layer (added Dec 2026)

`bas_controller/ems.py` adds cleanroom/warehouse/lab environmental
monitoring: temperature, humidity and differential-pressure limits
per room class, excursion detection, an alarm acknowledgement
workflow (open -> acknowledged -> closed, close note required), a
hash-chained append-only audit trail so edits to history are
detectable, and per-room trending summaries for reporting. 8 new
tests in `tests/test_ems.py`; suite now 35 tests. Synthetic data;
not a validated GxP system and no 21 CFR Part 11 claim.

## Home-energy layer (added Dec 2026)

`bas_controller/home_energy.py` turns hourly smart-home energy data
(thermostat, EV charger, water heater, rooftop solar, home battery)
plus utility time-of-use rates and grid-cleanliness scores into the
core of a home-energy feature: validated hourly readings with device
breakdowns, net grid import after solar self-consumption, daily cost
and peak-share summaries, a visualization-ready hourly chart series
(use, solar, price, period, clean score), a same-hour-mean next-day
usage forecast over past days, a cheapest-and-cleanest contiguous
window search for flexible loads (score = price - clean weight x
clean score, windows may wrap past midnight), and a plain-language
automation plan (charge the EV in the best window with saving vs
peak, discharge the battery across peak hours charged first from
solar surplus, pre-cool instead of peak thermostat load), each step
carrying its reason and numbers. `run_home_energy_demo.py` runs it
end to end on a seeded day (25.2 kWh used, 18.0 kWh solar, 16.6 kWh
net import costing $4.82, 56% of import in peak hours; shifting a
21 kWh EV charge to the 00:00 window saves $5.46 vs peak price).
11 new tests in `tests/test_home_energy.py`; suite now 46 tests.
Synthetic data only; illustrative rates, not a real utility tariff,
and no Swift/iOS, HomeKit, or Matter claim -- this is the Python
data/automation core such a feature would sit on.
