# Durable Workflow SDK Runtime

A single-machine model of a durable-execution SDK and its language runtime —
the kind of SDK Temporal's SDK (Language Runtime) team builds: SDKs are not
thin clients, they are runtime environments that run application code
durably and deterministically, coordinating with a server via event history.

Built for **Temporal Technologies — Software Engineer II, SDK (Language
Runtime)** (Ashby 91660191-6142-4910-82f0-3ec16dc40519, Remote US, posted
2026-12-10). Written in Python (a verified skill; Java is the other).
Go/Rust/.NET/TypeScript/Ruby SDK work and deep language-runtime internals
are **not** claimed — see Honest limits.

## What it does
- **Workflow/activity SDK API** (`durable_sdk/context.py`) — `@workflow` /
  `@activity` decorators and a deterministic `WorkflowContext`:
  `execute_activity`, `sleep` (durable timer), `side_effect`, `wait_signal`,
  `patched` (versioning), plus deterministic `now()` / `random()` / `uuid()`
  so workflow code never reads wall-clock or entropy directly.
- **Event history** (`durable_sdk/history.py`) — append-only command/event
  log with JSON round-trip and a SHA-256 digest.
- **Replay engine** (`durable_sdk/engine.py`) — re-executes workflow code
  against recorded history after a crash: activity, timer and side-effect
  results come from history (activities are not re-run), the virtual clock
  is rebuilt from timer events, and any command-sequence mismatch raises
  `NonDeterminismError`. Activities retry with a bounded attempt count.
- **Worker** (`durable_sdk/worker.py`) — task-queue polling worker that
  drains workflow tasks and records results/errors per workflow id.
- **Non-determinism lint + CLI** (`durable_sdk/nondet.py`, `cli.py`) — AST
  check flagging `time.time`, `random.random`, `uuid.uuid4`,
  `datetime.now` in workflow code, with the deterministic replacement;
  `python -m durable_sdk.cli check <file>` (exit 1 on findings). This is
  the publicly-usable-library tooling/documentation surface in miniature.

## Run it
```bash
python run_demo.py            # run + replay; activity runs once
python -m pytest -q           # test suite
python -m durable_sdk.cli check run_demo.py
```

## Honest limits
Python standard library only; no Temporal Server, no gRPC, no real
persistence, no Go/Rust/Java SDK code. It models durable-execution
semantics (history, replay, determinism, timers, signals, versioning) at
single-machine scale — it is not Temporal and claims no production use.

## Tests

- **12 passed, 0 failed** (pytest, Dec 11, 2026; run `python -m pytest -q`).
- Demo: run + replay returns identical result with the activity executed once.
