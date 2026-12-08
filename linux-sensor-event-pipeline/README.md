# Linux Sensor Event Pipeline

A portfolio project for the **CrowdStrike — Sr. Software Engineer II, Sensor, Linux Guardian** application (Req R30636, New York, NY, hybrid). It models the event-processing core of a Linux endpoint sensor: system events arrive at high rate, are queued in a bounded ring buffer, normalized, correlated by detection rules, and shipped as batched telemetry to a cloud sink — with explicit drop and loss accounting so reliability is measurable, not assumed.

**Honest scope:** this is a Python model of the sensor's *event-processing design* (concurrency, backpressure, correlation, telemetry batching). It is NOT kernel code, NOT eBPF, and NOT a real driver: no kernel internals, no system calls, no real process/file/network observation. All events are synthetic and seeded. C++ and Linux kernel internals are gaps on the author's record and are not claimed here.

## Problem statement

A Linux sensor processes thousands of events per second from core OS subsystems (file system, memory, process, networking) and must:

- never block the producer when the consumer lags, but never silently lose events either;
- correlate events across subsystems (an exec followed by an outbound connection) cheaply, in a bounded window;
- ship telemetry to the cloud in batches, retrying failed flushes, and account for any record it cannot deliver.

## What it does

1. **Generate** (`linux_sensor/events.py`) — seeded synthetic events (process exec, file open, network connect, memory alloc) from a small process tree, timestamp-ordered. Two attack patterns are planted deterministically: an unsigned binary executed from `/tmp` that then connects out, and a burst of 12 file opens from one pid in under a second.
2. **Queue** (`linux_sensor/ring.py`) — a bounded, thread-safe ring buffer. `put` never blocks; when full it drops the newest event and counts it (`RingStats.dropped`, `loss_rate`), so backpressure is visible.
3. **Detect** (`linux_sensor/rules.py`) — three rules, each stating what it covers and what it misses: `unsigned_exec_outbound` (high), `file_access_burst` (medium), `suspicious_parent_chain` (medium).
4. **Ship** (`linux_sensor/telemetry.py`) — a size-or-time batcher with retry + backoff and loss accounting; the cloud sink is an in-memory stand-in so the whole path is testable offline.
5. **Pipeline** (`linux_sensor/pipeline.py`) — one producer thread feeds the ring; N consumer threads drain it, run rules over a sliding window, and hand findings + event summaries to the batcher. One `RunReport` states events generated / processed / dropped, findings, telemetry shipped / lost, failed flushes.

## Run it

```bash
python3 -m pytest tests/ -q       # 77 tests
python3 run_demo.py               # end-to-end demo (500 events)
python3 run_device_demo.py        # embedded device demo (watchdog + OTA)
python3 run_access_demo.py        # door access-control demo (grant/deny/alarm/fail-secure)
python3 -m linux_sensor.cli --events 500 --workers 2
```

## Embedded device extension (Verkada — Embedded Software Engineer, University Graduate 2027)

Added Dec 6, 2026 for the Verkada application (Greenhouse 5298961007, San Mateo, CA). The device side of the same sensor story, as a Python model in `linux_sensor/device.py`:

6. **Device** (`linux_sensor/device.py`) — a simulated camera-class embedded device: an I2C-style register map (`RegisterMap`: byte-wide registers, read-only device-id/revision, every access logged, out-of-range and read-only writes rejected); a USB interface (`UsbDevice`/`UsbEndpoint`: attach, enumerate, transfers validated against endpoint direction and max packet size, oversized or misdirected transfers rejected, never silently truncated); an OTA firmware update (`OtaUpdate`: download in chunks, CRC-32 verify, apply only a staged image, a failed verify keeps the old version — rollback); and a hardware watchdog (`Watchdog`: the main loop must pet it, a stall past the timeout trips a reset). `EmbeddedDevice.tick()` advances simulated time, samples a seeded temperature sensor, and emits device events.
7. **Tests** (`tests/test_device.py`) — 26 tests: register read/write/errors/block reads/transaction log, USB enumerate/transfer/direction/packet-size/duplicate-endpoint errors, OTA happy path/bad checksum/apply-before-verify/download-before-start, watchdog expiry/pet, device tick determinism, stalled-loop reset, healthy-loop zero resets, health report.

**Honest scope for this extension:** the register map is a dict, USB transfers are validated calls, and the OTA image is a byte string — there is no I2C bus, no USB stack, no real flash, and no kernel driver. Embedded Linux, Yocto, C, Linux device drivers and kernel patches are gaps on the author's record and are not claimed here.

## Access-control extension (Verkada — Embedded Software Engineer, Access Control)

Added Dec 8, 2026 for the Verkada Access Control application (Greenhouse 5319199007, San Mateo, CA). The door side of the same device story, as a Python model in `linux_sensor/access.py`:

8. **Door controller** (`linux_sensor/access.py`) — a cloud-managed door controller: credentials (badge or PIN) with active/revoked/expired status and per-credential schedule windows (weekdays + minutes of day); `DoorController.present()` grants only an active credential inside its schedule while the door is not in alarm, and unlocks the door for a bounded hold-open window; open/close relocks the door; a door held open past the limit or opened while locked raises an alarm; every grant, denial and alarm is written to an append-only audit log. `fail_secure()` locks the door immediately — the state a watchdog reset must leave it in.
9. **Tests** (`tests/test_access.py`) — 23 tests: schedule inside/outside/weekend windows and invalid windows, duplicate enrolment, revoke, grant in schedule, deny for revoked/expired/unknown/out-of-schedule credentials, audited denial reasons, open-then-close relock, forced-entry alarm, no presentation while in alarm, alarm clear, grant expiry after the hold-open window, held-open alarm, fail-secure lock, audit summary counts.

**Honest scope for this extension:** credentials are in-memory records, times are passed in explicitly, and the door is a state machine — there is no badge reader, PIN pad, lock relay, real clock or cloud sync. Real access-control hardware, secure elements and credential provisioning are gaps on the author's record and are not claimed here.

## Access demo output (`python3 run_access_demo.py`)

```
badge-101 Mon 09:00: True
door state after open: open
door state after close: locked
badge-101 Mon 19:00: False
badge-102 Mon 09:00: False
badge-999 Mon 09:00: False
pin-201 Mon 09:00: True
door state after held open: alarm
door state after fail-secure: locked
audit: {'door_id': 'door-01', 'state': 'locked', 'credentials': 3, 'granted': 2, 'denied': 3, 'alarm': 1, 'system': 1, 'audit_records': 7}
```

## Device demo output (`python3 run_device_demo.py`)

```
healthy ticks: 10, resets: 0
[16s] temperature: temperature 23.43 C
[16s] watchdog_reset: watchdog expired after 5.0s; device reset #1
resets after stall: 1
USB endpoints enumerated: 3
USB bulk IN transfer: 12 bytes
OTA verify (good image): True
OTA apply: version 2.0.0
OTA verify (bad image): False
OTA rollback version: 1.0.0
health: {'device_id': 'cam-01', 'uptime_s': 16.0, 'resets': 1, 'register_transactions': 11, 'usb_transfers': 1, 'events': 12}
```

## Demo output (500 events, seed 7)

```
events generated: 514
events processed: 514
events dropped by ring buffer: 0
findings: 2
  [high] unsigned_exec_outbound: Unsigned binary /tmp/.hidden/updater executed then connected to 203.0.113.44:4444 within the correlation window.
  [medium] file_access_burst: 10 file opens from pid 211 in 0.5s (latest: /etc/shadow.9).
telemetry records shipped: 516
telemetry records lost: 0
failed flush attempts: 0
```

(Note: 514 events are generated from a request for 500 — the two planted patterns add 14 events. The burst rule fires once per burst: a 2s per-pid cooldown suppresses refires, so the 12-event planted burst yields a single finding.)

## Skills used

Only skills Dharma has verified: Python, Linux, Bash, SQL, PyTest, Git, Jenkins/GitLab CI, Kubernetes, Docker, Terraform, EKS, AWS. No C++, no eBPF, no kernel work is claimed — those are the role's gaps, stated plainly in the application notes.

## Honest limits

- In-process Python only: no real kernel observation, no eBPF, no driver, no cross-platform (Windows/Mac) shared components.
- The process tree and parent expectations are a fixed seeded map, not a real process tree; the parent-chain rule would need a live tree to be useful in production.
- Telemetry goes to an in-memory sink, not a real cloud endpoint; retry backoff is demo-scale (10ms steps).
- Detection rules are heuristic correlations, not a verdict engine: the burst rule has no allowlist for legitimate bulk readers (backups, indexers).
