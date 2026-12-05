# Prepayment Model Serving API

A versioned model-serving API that takes an ML prepayment model from a
notebook-style function to a production-shaped service: validated
requests, a champion/challenger model registry, per-model latency and
error metrics, and a plain HTTP server — built as the role project for
the Freddie Mac Software Engineering Professional role (JR17779,
McLean, VA, Financial Engineering), whose team turns ML models into
production applications and APIs.

All data is synthetic and seeded in code. No real loan, borrower, or
Freddie Mac data appears anywhere, no model here was fitted to real
data, and nothing here was used in production or by any real company.

## What it does

- **Versioned prepayment models** (`prepayment_serving/model.py`,
  `registry.py`) — v1 `psa-benchmark` (PSA ramp: CPR rises to 6% over
  30 months) stays registered as the challenger; v2 `logistic-refi`
  (PSA ramp scaled by a logistic refinance-incentive term from WAC vs.
  current rate, LTV, and FICO) is the champion and the default. The
  scale factor is capped to [0.5, 1.5] so no single loan drifts far
  from the benchmark, which keeps challenger comparisons meaningful.
- **Schema validation** (`schema.py`) — every field is range- and
  type-checked before any model runs; a bad request returns HTTP 422
  with per-field errors, never a stack trace or a silent default.
- **Serving layer** (`api.py`) — one `serve()` entry point returning
  `(status, payload)`: 200 with CPR, SMM, and expected monthly prepaid
  principal; 422 for invalid input; 400 for an unknown model version.
- **Metrics** (`metrics.py`) — per-model request/error counts and
  exact nearest-rank p50/p95 latency, exposed at `GET /metrics`.
- **HTTP server** (`server.py`) — standard-library only, no web
  framework: `GET /health`, `GET /metrics`, `POST /score`. A
  `Dockerfile` runs the same service in a container.

## Demo (seeded sample loan)

Loan: WAC 7.5%, current rate 6.0%, age 36 months, LTV 0.80, FICO 720,
balance $400,000.

```
$ python3 run_demo.py
200 {'loan_id': 'LN-1', 'model_version': 'v2', 'cpr': 0.075239,
     'smm': 0.006497, 'monthly_prepayment': 2598.86, 'latency_ms': 0.067}
200 {'loan_id': 'LN-1', 'model_version': 'v1', 'cpr': 0.06,
     'smm': 0.005143, 'monthly_prepayment': 2057.21, 'latency_ms': 0.017}
```

The champion scores CPR 7.52% ($2,598.86 prepaid in a month) against
the PSA benchmark's 6.00% ($2,057.21) on the same loan — the 1.5pp rate
incentive lifts prepayment above benchmark, and both numbers are
reproducible from the seeded inputs above.

## Run

```bash
pip install -r requirements.txt   # pytest only; the service is stdlib-only
bash run_tests.sh                 # 28 pytest tests
python3 run_demo.py               # scores the sample loan with v2 and v1
PORT=8080 python3 -m prepayment_serving.server   # POST /score, GET /health, GET /metrics
```

## Tests — 28 pytest tests, all passing

- `tests/test_model.py` — PSA ramp (0% at age 0, 2.4% at 12 months,
  6% from month 30), logistic champion vs. benchmark, SMM conversion.
- `tests/test_schema.py` — missing, mistyped, out-of-range, and
  unknown fields, each named in the 422 details.
- `tests/test_registry.py` — champion default, v1 pinning, unknown
  version rejected, champion/challenger roles.
- `tests/test_api.py` — exact scores for the sample loan (v2 CPR
  0.075239, v1 CPR 0.06), 422/400 statuses, metrics counting.
- `tests/test_metrics_server.py` — percentile math plus a live-server
  end-to-end test (`/health`, `/score`, `/metrics`) over real HTTP.

## Layout

```
prepayment-model-serving-api/
  prepayment_serving/   model.py  schema.py  registry.py  api.py  metrics.py  server.py
  tests/                test_model.py  test_schema.py  test_registry.py
                        test_api.py  test_metrics_server.py
  run_demo.py  run_tests.sh  requirements.txt  Dockerfile
```
