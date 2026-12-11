# Endpoint Fleet Management Platform

A portfolio project for a Senior Client Platform Engineer role: the
server-side logic of an endpoint-management platform — device
enrollment across macOS, Windows, Linux, Android and iOS/iPadOS;
configuration profiles (Wi-Fi, VPN, security controls); staged app
deployment; OS update / patch compliance; certificate issuance and
rotation for Wi-Fi and VPN; and a fleet compliance report.

Updated Dec 7, 2026 for the Amazon Systems Development Engineer,
Managed Edge Compute (Amazon Robotics) application (Job ID 10621963):
an edge-compute provisioning module (`fleet/edge_provisioning.py`) that
assigns Yocto/mkosi OS images per hardware platform (x86, ARM, NVIDIA
GPU, embedded), runs devices through imaging, certificate issuance,
configuration and health-check stages in canary-first waves, tracks
provisioning time, and surfaces devices that fail a stage or report
degraded disk I/O.

**Demo project. All devices, people, partners, apps and certificates
are synthetic examples.** Nothing here describes a real company's
fleet, a real MDM vendor (Jamf, JumpCloud, Hexnode, Iru or any other),
or a real deployment. It models the platform logic in plain Python
(standard library only), with no OS-specific code and no real device
management protocol.

## Skills used

Only skills Dharma has verified: Python, Bash, Linux, SQL, Git,
PyTest, CI (GitLab CI / Jenkins), Kubernetes, Terraform, EKS, REST
APIs. This project does **not** claim production MDM, Jamf, JumpCloud,
Hexnode or Iru experience, and it does not claim macOS/Windows
endpoint administration at production scale — the JD's endpoint /
device-management focus is a stretch vs his quant and data-engineering
profile, and the honest overlap is Python/Bash/PowerShell scripting,
Linux administration, automation, testing and data pipelines.

## What is inside

- `fleet/devices.py` — device registry: enrollment on the five
  supported platforms, unenroll/retire, per-platform counts, and
  partner scoping (a partner organisation only ever sees its own
  devices).
- `fleet/profiles.py` — configuration profiles (Wi-Fi, VPN, security,
  restrictions) with validation of required settings per kind, group
  assignment, and per-device resolution filtered to the device's
  platform.
- `fleet/apps.py` — staged app deployment: deterministic canary slice,
  install states, retries up to 3 attempts, then failed devices are
  surfaced instead of retried forever.
- `fleet/patching.py` — per-platform target OS versions, numeric
  (segment-wise) version comparison, overdue list worst-first, and a
  fleet patch-compliance rate.
- `fleet/certs.py` — Wi-Fi/VPN client certificates: issue (blocks a
  duplicate live cert), renew, expiring-within-N-days queue, expired
  list.
- `fleet/compliance.py` — per-device security-control checks (disk
  encryption, firewall, OS version, live Wi-Fi/VPN certs) and a fleet
  report naming every failing device and the exact control that failed.
- `fleet/edge_provisioning.py` — edge compute provisioning: OS images
  per hardware platform (x86, ARM, NVIDIA GPU, embedded) built with
  Yocto or mkosi; image assignment rejected when hardware mismatches;
  staged provisioning (imaging, certifying, configuring, health-check)
  in canary-first waves per site; provisioning time tracked per device;
  devices failing a stage or reporting degraded disk I/O or a bad
  kernel fail at the health check and surface in `needs_attention()`.
- `run_fleet_demo.py` — demo over a synthetic 12-device fleet; writes
  `fleet_demo_report.json`.
- `run_edge_provisioning_demo.py` — demo provisioning a synthetic
  8-device edge fleet across two sites.

## Demo results

`python3 run_fleet_demo.py` on the synthetic fleet:

- 12 devices enrolled across all 6 platforms (macOS 3, Windows 3,
  Linux 2, Android 2, iOS 1, iPadOS 1); partner-acme sees only its own
  3 devices.
- Canary (25%) of the endpoint-agent rollout: 2 devices installed.
- Overdue patches: MBP-002 (macOS 14.6 vs 15.0), WIN-102 (Windows
  10.22 vs 11.23), LIN-202 (Linux 22.04 vs 24.04), AND-302 (Android
  13.0 vs 14.0) — patch compliance rate 0.667.
- Certificates expiring within 30 days: 5 (MBP-002 and AND-302 Wi-Fi +
  VPN, plus WIN-102's expired VPN cert).
- Fleet compliance: 8 of 12 compliant (67%) — failures are WIN-102
  (disk encryption off, OS below target, VPN cert expired), LIN-202
  (firewall off, OS below target), MBP-002 and AND-302 (OS below
  target).

## Sensor quality update (Dec 11, 2026)

Updated for the CrowdStrike Software Engineer II, Sensor Quality MatriX
role (Req R30742): `fleet/sensor_quality.py` is the backend behind a
sensor release-quality dashboard. It ingests per-release health signals
(crash rate, install failures, p95 CPU/memory, detection latency,
heartbeat gaps) per platform cohort, scores each release 0-100 with
warn/fail thresholds and a healthy/watch/unhealthy verdict, compares a
release with the previous one and flags regressions, ranks repos by a
repo-health risk score (stale PRs, CI failure rate, flaky tests, days
since release) into an attention queue for a repo-health rotation, and
emits one dashboard summary dict — endpoint-weighted health score,
unhealthy releases, attention queue — as the single source of truth a
dashboard frontend would consume. Re-ingesting a version+platform
replaces rather than duplicates. Demo: `python3
run_sensor_quality_demo.py` writes `sensor_quality_report.json`
(Windows 7.24.0 scores 89.1/watch on a crash-rate regression vs 7.23.0;
endpoint-weighted score 96.0 across 4.85M synthetic endpoints).
`tests/test_sensor_quality.py` adds 12 tests. Honest scope: plain
Python, in-memory, synthetic data — no Django, React, LogScale,
PostgreSQL or Valkey is used or claimed; it models the metrics/API
logic those tools would sit behind.

## Tests

`python3 -m pytest tests/ -q` — 48 tests, all passing:

- Devices: enrollment, duplicate rejection, unsupported platform,
  unenroll/retire, partner scoping, per-platform counts.
- Profiles: required-settings validation, per-device filtering by
  platform and group, unknown-profile assignment rejected.
- Apps: canary slice, retry limit then exhausted, retry resets a
  failed install to pending.
- Patching: numeric version comparison (14.10 > 14.2), overdue list,
  compliance rate, no-policy platform returns None.
- Certs: duplicate live cert blocked, renewal, expiry window,
  expired detection, invalid dates rejected.
- Compliance: report names each failing control per device.
- Sensor quality: healthy/warn/fail scoring and verdicts, threshold
  boundaries, input validation, re-ingest replaces, regression
  compare, repo-risk ranking, endpoint-weighted dashboard.
- Edge provisioning: image rejected for wrong hardware or build tool,
  provisioning needs an image before it can start, full run reaches
  ready with a certificate issued in 10 minutes, degraded disk I/O
  and bad kernel fail at the health check, canary wave split, per-site
  waves, failed-device attention list, summary counts and average
  provisioning time.

`python3 run_edge_provisioning_demo.py` on the synthetic 8-device edge
fleet across two sites: canary wave of 2 devices, then the other 6;
7 devices ready in 10 minutes each, 1 failed (EDGE-106, degraded disk
I/O at the health check) and listed under needs attention.

## Honest limits

- In-memory only, single process, no persistence, no real MDM
  protocol, no real device enrollment, no real certificate authority.
- The fleet, partners, apps and certificates are synthetic; the
  compliance numbers describe the demo fleet, not any real fleet.
- This project shows the shape of endpoint-platform work (enrollment,
  profiles, staged rollout, patching, certs, compliance) at demo
  scale. It does not prove production endpoint-management experience.
