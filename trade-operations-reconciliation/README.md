# Trade Operations Reconciliation

Trade processing, three-way reconciliation, settlement lifecycle, and
operational automation for a global trading operations desk — the work
the DRW Unified Platform Trade Operations team does: trade processing,
reconciliation, settlement, and operational automation across
traditional and digital-asset markets.

Built as the role project for the DRW — Senior Software Engineer,
Global Trading Operations (Clojure) application (Greenhouse job
8417238, Nov 2026): server-side development, high-availability
systems, micro-service architecture, domain driven design, functional
paradigms, SQL, Linux, and exchange-trading knowledge.

**All data is synthetic and seeded (seed 42).** No real market data,
trades, counterparties, or exchange connectivity is involved, and
nothing here is a claim about any real firm or production system.

## What it does

1. **Ingest** (`tradeops/ingest.py`): parses a trade-feed CSV, validates
   every row (side, positive quantity/price, ISO date), rejects bad rows
   without failing the run, and deduplicates by trade_id — re-ingesting
   the same feed is idempotent.
2. **Domain model** (`tradeops/models.py`): immutable trades, executions
   and settlement records; pure functions for notional, T+1 settlement
   dates (weekends skipped), fail-ageing buckets, and cash projection.
   The settlement instruction is a small state machine
   (PENDING → INSTRUCTED → MATCHED → SETTLED, FAILED after 3 attempts)
   with exponential backoff between retries.
3. **Reconciliation** (`tradeops/reconcile.py`): three-way matching —
   internal trades vs venue executions vs custodian settlement records.
   Breaks are typed (MISSING_EXECUTION, MISSING_TRADE, QTY_MISMATCH,
   PRICE_MISMATCH, MISSING_SETTLEMENT, SETTLEMENT_QTY_MISMATCH) with a
   severity. Every price difference is flagged; trivial ones are
   auto-accepted later, never silently ignored.
4. **Operational automation** (`tradeops/automation.py`): auto-resolves
   price breaks inside the $0.01 tolerance with an audit entry, builds
   a prioritised ops queue (P1 first), computes the retry plan for
   failed settlement instructions, and tracks the settlement rate and
   unsettled cash.
5. **Store** (`tradeops/store.py`): SQLite with plain SQL — trades,
   executions, settlements, breaks, and an append-only audit log, with
   indexes on trade date, symbol, open breaks, and audit trade_id.
   Queries answer the desk's questions: open breaks by kind, trades
   past settlement date with no SETTLED record.
6. **Report** (`tradeops/report.py`): the morning ops dashboard —
   match counts, settlement rate, breaks by kind, fail ageing, cash due
   on unsettled trades, and the ops queue.

## Quick start

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
python3 run_demo.py            # writes demo_out/report.txt, report.json, tradeops.db
.venv/bin/python -m pytest tests/ -q    # 30 tests
```

## Demo output (seed 42)

- 60 trades ingested, 0 rejected; re-ingest is idempotent (second save inserts 0 rows).
- Executions matched: 54 of 60; 7 breaks (2 missing executions, 2 qty
  mismatches, 1 price mismatch of $0.50, 1 price mismatch of $0.005
  auto-resolved within tolerance, 1 orphan execution).
- Settlements matched: 57 of 60; settlement rate 95.0%; 3 breaks
  (1 missing record, 1 failed settlement, 1 qty mismatch).
- Ops queue: 9 open tasks (5 P1, 4 P2); unsettled trades: 2.
- Settlement lifecycle: one instruction settles (PENDING → INSTRUCTED
  → MATCHED → SETTLED); one fails out after 3 attempts (FAILED).
- See `demo_out/report.txt` and `demo_out/report.json` for the full run.

## Honest limits (read before claiming anything from this project)

- Synthetic seeded data only; no live exchange, custodian, or clearing feed.
- Written in Python, not Clojure: the posting lists high-availability
  Clojure systems as "ideally" — this project demonstrates the domain
  logic (domain modeling, pure functions, immutable records) that maps
  onto Clojure, but it is not Clojure experience and the resume does
  not claim it. The Clojure gap stays flagged in the application notes.
- Single-process SQLite store, not a high-availability cluster: no
  replication, no failover, no latency measurement under load.
- T+1 settlement skips weekends only; no holiday calendar.
- No JVM, Kubernetes, Ansible, nginx, or RabbitMQ is run here; the
  modules are structured as small, lightly-coupled services so the
  micro-service shape is visible at project level.
