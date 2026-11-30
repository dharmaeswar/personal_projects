# Accelerator unit-cost economics (`capplanner/gpu_cost.py`)

Added Nov 30, 2026 for the Apple Senior Software Engineer, Capacity
Planning role: the same capacity-planning toolkit, extended from DynamoDB
partitions to GPU / TPU capacity — the JD's core deliverable is data
pipelines, models and analytical tools for infrastructure demand,
utilization, capacity and cost, starting with third-party cloud GPUs,
TPUs, compute and storage.

## What it does

- **Billing ingest** (`normalize_billing_row`) — normalizes one cloud
  billing row (AWS, GCP or Azure) into provider, service, usage hours,
  unit rate and billed cost; derives billed cost as usage x rate when the
  export omits it, and rejects unknown providers or negative values.
- **Measured unit cost** (`measured_unit_cost`) — cost per GPU hour from
  *measured* production utilization, not provisioned hours, so idle
  capacity shows up as a higher cost per used hour instead of being hidden.
- **Unit economics** (`cost_per_job`, `cost_per_million_tokens`) — cost per
  job and cost per 1M tokens, the two unit costs the JD names.
- **Forecasted need** (`required_accelerator_hours`) — accelerator hours
  for a forecast job count at a measured GPU-hours-per-job rate, with
  headroom held above the forecast so a demand burst does not queue.
- **Reconciliation** (`reconcile_to_finance`) — compares a modelled cost
  total with the financial source of truth and reports the variance and
  whether it is within tolerance (default 1%). A model outside tolerance
  is flagged, not trusted.
- **Roll-up** (`unit_economics`) — one call for a planning period: total
  billed, cost per GPU hour, cost per job, cost per 1M tokens, a
  per-provider breakdown, and the finance reconciliation when a finance
  total is supplied.

## Run it

```bash
python -m pytest tests/test_gpu_cost.py -q
```

```python
from capplanner import gpu_cost

rows = [
    {"provider": "aws", "service": "gpu-h100",
     "usage_hours": 100, "unit_cost_usd": 2.50},
    {"provider": "gcp", "service": "tpu-v5",
     "usage_hours": 40, "unit_cost_usd": 3.0},
]
print(gpu_cost.unit_economics(rows, measured_gpu_hours=120,
                              jobs=370, tokens=1_000_000,
                              finance_total_usd=370.0))
print(gpu_cost.required_accelerator_hours(1000, 0.5, headroom=0.25))
```

## Honest limits

Python standard library only. No cloud API is called and no real billing
export is read — rates, hours, jobs and token counts are planning figures
supplied by the caller. The module does not claim production AWS, GCP or
Azure billing experience; it models the same calculations a capacity
planning pipeline performs on those inputs.
