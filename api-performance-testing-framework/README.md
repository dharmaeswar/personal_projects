# API Performance Testing Framework

An end-to-end performance-testing framework in pure Python (standard library
only, plus pytest for the test suite). It designs and executes load tests
against an HTTP endpoint, measures latency and throughput, evaluates the run
against SLAs and benchmarks, and writes JSON + Markdown reports that can gate
a CI pipeline.

Built as a portfolio project for the Ironclad Senior Software Engineer
application (Req. 22614.18.3): a role whose duties centre on performance
testing — designing and executing performance tests, owning the end-to-end
performance-testing strategy, monitoring metrics, building testing
frameworks, and refining benchmarks, KPIs and SLAs. All data is synthetic;
the bundled target server is a local test fixture, not a real service.

## What it does

- **Load runner** (`perfload/runner.py`) — concurrent workers (thread pool)
  fire requests at a target URL for a fixed duration or a fixed request
  count, recording latency, status code and success for every request.
  A single request never raises: HTTP errors and timeouts are recorded as
  failed samples with status 0 when the request never completes.
- **Metrics** (`perfload/metrics.py`) — latency percentiles (p50/p90/p95/p99),
  mean/min/max, throughput (req/s), error rate, status-code breakdown and a
  latency histogram, all computed from the recorded samples.
- **SLAs and benchmarks** (`perfload/sla.py`) — an `SLA` checks a run against
  p95, error-rate and throughput thresholds and names exactly which check
  failed. A `Benchmark` compares a run with a stored baseline and flags a
  regression only when a metric moves beyond its tolerance (latency/error
  worse when higher, throughput worse when lower).
- **Reports** (`perfload/report.py`) — the same run rendered as JSON (for CI)
  and Markdown (for humans), with a single verdict: `PASS`, `FAIL` (SLA
  broken) or `REGRESSION` (benchmark regressed).
- **Structured logging and tracing** (`perfload/logging_setup.py`) — JSON log
  lines with timestamp, level, message, trace id and fields; a minimal span
  model (trace id, parent id, duration, attributes) in the shape an APM tool
  such as Datadog or New Relic consumes, with no vendor SDK.
- **Local target server** (`perfload/target.py`) — a stdlib HTTP server with
  `/fast`, `/slow?delay=`, and `/flaky` endpoints so the framework can be
  exercised and tested with no external service.

## Usage

```bash
pip install -r requirements.txt

# Load-test a URL for 10 seconds at 10-way concurrency, fail if p95 > 250 ms
# or the error rate tops 1%; write report.json and report.md.
python run_loadtest.py --url http://127.0.0.1:8000/fast \
    --concurrency 10 --duration 10 \
    --sla-p95 250 --sla-error-rate 1 --out report

# Demo: three scenarios against the bundled local server.
python run_demo.py   # writes demo_out/fast.md, slow.md, flaky.md
```

Exit code is 0 when the SLA passes (or no SLA was given) and 1 when it
fails, so the command can gate a CI pipeline.

## Tests

```bash
python -m pytest tests/ -q
```

20 tests: percentile math, summary aggregation, histogram buckets, SLA
pass/fail naming, benchmark regression detection, the runner against the
local target server (fast/slow/flaky), report verdicts, structured-log JSON
shape, and span nesting/export. No network access beyond localhost.

## Honest limits

- The runner measures one process on one machine; it is not a distributed
  load generator and does not model think time, ramp-up or user sessions.
- Latency is measured client-side, so it includes local scheduling noise.
- The tracing model records spans locally; it does not ship them to an APM
  backend. Datadog/New Relic integration is a named extension point, not a
  claim: the span JSON matches the shape those tools ingest.
- Go is not used here (the JD lists Python, Go or Java); the framework is
  Python, which the JD accepts as one of the three.
