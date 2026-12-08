# SSD Customer Tool Suite

A host-level customer tool app for SanDisk Client and Enterprise SSDs,
built as the role project for the **SanDisk — New College Graduate,
Associate Software Engineer (Req 4795, Rochester MN)** application.
It models the core of that role's work: release new features and bug
fixes for the Customer Tool Apps — host-level applications that run on
Windows or Linux and support all SanDisk Client and Enterprise SSDs —
with senior engineers reviewing the work, and verify what AI tools
produce by reading the diff, running the tests, and understanding every
line before it goes up for review.

**Honest scope:** this is a Python model of a host tool's validation
core, driven by seeded device fixtures in the shape of NVMe Identify
Controller data and SMART / Health logs. It is NOT a real NVMe driver,
NOT Qt (Qt is a gap on the author's record and is not claimed here),
and it talks to no real SSD: there is no hardware, no real NVMe
commands, and no Windows/Linux device access. All drive data is
synthetic and seeded. NVMe protocols and OCP specifications are
implemented as the spec thresholds the checks judge against, from the
published OCP Datacenter NVMe SSD Specification — the author has not
shipped production NVMe or OCP code.

## Problem statement

A customer support engineer plugs in a drive and needs a straight
answer before the drive goes back to a customer:

- what drive is this — model, serial, firmware, capacity, namespaces;
- is it healthy — temperature, endurance used, media errors, spare;
- does it meet the OCP spec thresholds for its class (Client vs
  Enterprise), and if not, exactly which check failed and why;
- may the current tool release ship to customers for this drive, or
  does a failing check block it.

## What it does

1. **Load** (`ssd_tool/device.py`) — parses a device fixture (NVMe
   Identify Controller data + SMART / Health log + optional OCP SMART
   fields) into typed data, rejecting missing fields, bad capacities,
   negative counters and out-of-range temperatures.
2. **Check** (`ssd_tool/ocp.py`) — seven OCP 2.x checks, each returning
   a stable id, PASS / WARN / FAIL, the measured value, the threshold
   and a plain-language message: critical warning, temperature (tighter
   band for Enterprise drives), percentage used, media errors,
   available spare, unsafe-shutdown rate, OCP endurance-group life.
3. **Report** (`ssd_tool/report.py`) — one `ValidationReport` per drive
   with an overall verdict and pass/warn/fail counts, written as JSON
   (the record filed with a support case) or CSV (the one-line-per-check
   summary for a spreadsheet or release dashboard), built from the same
   results so the two forms can never disagree.
4. **Release gate** (`ssd_tool/report.py`) — blocks the release on any
   FAIL and names the failing checks; a WARN-only report ships with the
   warnings attached.
5. **CLI** (`ssd_tool/cli.py`) — `identify`, `health`, `validate`
   (`--format json|csv`, `--output`), and `release-gate` commands,
   with exit codes 0 (pass / may ship), 1 (fail / blocked), 2 (bad
   device fixture).

## Run it

```bash
python3 -m pytest tests/ -q       # 37 tests
python3 run_demo.py               # validate both fixture drives
python3 -m ssd_tool.cli --device fixtures/healthy_client_drive.json identify
python3 -m ssd_tool.cli --device fixtures/healthy_client_drive.json validate
python3 -m ssd_tool.cli --device fixtures/failing_enterprise_drive.json validate --format csv
python3 -m ssd_tool.cli --device fixtures/failing_enterprise_drive.json release-gate
```

## Fixtures

- `fixtures/healthy_client_drive.json` — a healthy Client SSD (45 C,
  12% used, 0 media errors): all 7 checks pass, release allowed.
- `fixtures/failing_enterprise_drive.json` — an Enterprise SSD at
  80 C with 14 media errors, 97% used and 3% OCP endurance left:
  5 checks fail, release blocked.

## Results

- Healthy Client drive: verdict PASS, 7 pass / 0 warn / 0 fail.
- Failing Enterprise drive: verdict FAIL, 5 fail (critical warning,
  temperature, media errors, available spare, OCP endurance) and
  1 warn (percentage used); the release gate blocks and names them.
