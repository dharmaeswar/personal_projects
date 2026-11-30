"""Unit-cost economics for accelerator capacity (GPU / TPU).

Extends the capacity planner's cost model to the core of infrastructure
capacity planning: turn measured production utilization and cloud billing
rows (AWS, GCP, Azure) into unit economics -- cost per GPU hour, cost per
job, cost per 1M tokens -- and reconcile the modelled total to a financial
source of truth.

All inputs are planning figures supplied by the caller. Nothing here calls
a cloud API, reads a real billing export, or claims a real price: the
hourly rates, job counts and token counts in the examples are synthetic
planning assumptions, and the reconciliation step exists precisely so a
model that drifts from finance is flagged instead of trusted.
"""

PROVIDERS = ("aws", "gcp", "azure")

# Planning-rate assumptions (USD), used only when the caller does not pass
# a rate. They are not real cloud prices.
DEFAULT_GPU_HOUR_RATE = 2.50   # USD per accelerator hour, planning figure
DEFAULT_CPU_HOUR_RATE = 0.05   # USD per vCPU hour, planning figure
DEFAULT_STORAGE_GB_MONTH = 0.02  # USD per GB-month, planning figure


def _require_number(value, name):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{name} must be a number")
    return float(value)


def _require_non_negative(value, name):
    value = _require_number(value, name)
    if value < 0:
        raise ValueError(f"{name} cannot be negative")
    return value


def normalize_billing_row(row):
    """Normalize one cloud billing row into a standard record.

    ``row`` is a dict with provider ("aws", "gcp" or "azure"), service
    (e.g. "gpu-h100", "tpu-v5", "cpu", "storage"), usage_hours,
    unit_cost_usd (rate per usage hour) and optionally billed_cost_usd.
    When billed cost is missing it is derived as usage x rate. Returns a
    dict with the same fields plus billed_cost_usd, all as plain values.
    """
    if not isinstance(row, dict):
        raise ValueError("billing row must be a dict")
    provider = str(row.get("provider", "")).lower()
    if provider not in PROVIDERS:
        raise ValueError(f"provider must be one of {PROVIDERS}")
    service = str(row.get("service", "")).strip()
    if not service:
        raise ValueError("service must be a non-empty string")
    usage_hours = _require_non_negative(row.get("usage_hours"), "usage_hours")
    unit_cost = _require_non_negative(row.get("unit_cost_usd"), "unit_cost_usd")
    billed = row.get("billed_cost_usd")
    if billed is None:
        billed = round(usage_hours * unit_cost, 4)
    else:
        billed = _require_non_negative(billed, "billed_cost_usd")
    return {
        "provider": provider,
        "service": service,
        "usage_hours": usage_hours,
        "unit_cost_usd": unit_cost,
        "billed_cost_usd": billed,
    }


def measured_unit_cost(billed_cost_usd, measured_hours):
    """Cost per measured hour: billed cost divided by measured utilization.

    Uses measured production hours (from telemetry), not provisioned hours,
    so idle capacity shows up as a higher cost per used hour instead of
    being hidden. Raises ValueError when measured hours are zero.
    """
    billed = _require_non_negative(billed_cost_usd, "billed_cost_usd")
    hours = _require_number(measured_hours, "measured_hours")
    if hours <= 0:
        raise ValueError("measured_hours must be positive")
    return round(billed / hours, 4)


def cost_per_job(total_cost_usd, jobs):
    """Unit cost of one job: total cost divided by completed jobs."""
    total = _require_non_negative(total_cost_usd, "total_cost_usd")
    jobs = _require_number(jobs, "jobs")
    if jobs <= 0:
        raise ValueError("jobs must be positive")
    return round(total / jobs, 4)


def cost_per_million_tokens(total_cost_usd, tokens):
    """Unit cost per 1M tokens: total cost divided by tokens, scaled to 1M."""
    total = _require_non_negative(total_cost_usd, "total_cost_usd")
    tokens = _require_number(tokens, "tokens")
    if tokens <= 0:
        raise ValueError("tokens must be positive")
    return round(total / (tokens / 1_000_000), 4)


def required_accelerator_hours(forecast_jobs, gpu_hours_per_job, headroom=0.25):
    """Accelerator hours needed for a forecast workload, with headroom.

    ``forecast_jobs`` is the expected job count, ``gpu_hours_per_job`` the
    measured GPU hours one job consumes. Headroom is the extra fraction
    held above the forecast so a demand burst does not queue. Returns a
    dict with the base hours, the headroom hours and the planned total.
    """
    jobs = _require_non_negative(forecast_jobs, "forecast_jobs")
    per_job = _require_non_negative(gpu_hours_per_job, "gpu_hours_per_job")
    if not 0 <= headroom < 1:
        raise ValueError("headroom must be in [0, 1)")
    base_hours = jobs * per_job
    planned = base_hours / (1 - headroom) if headroom else base_hours
    return {
        "forecast_jobs": jobs,
        "gpu_hours_per_job": per_job,
        "base_gpu_hours": round(base_hours, 2),
        "headroom_hours": round(planned - base_hours, 2),
        "planned_gpu_hours": round(planned, 2),
    }


def reconcile_to_finance(model_total_usd, finance_total_usd, tolerance=0.01):
    """Reconcile a modelled cost total to the financial source of truth.

    Returns the absolute variance, the variance as a fraction of the
    finance total, and whether the model is within ``tolerance`` (default
    1%). A model outside tolerance is NOT trusted: the caller must fix the
    inputs instead of reporting the modelled number.
    """
    model = _require_non_negative(model_total_usd, "model_total_usd")
    finance = _require_non_negative(finance_total_usd, "finance_total_usd")
    if finance == 0:
        raise ValueError("finance_total_usd must be positive")
    variance = round(model - finance, 2)
    variance_fraction = round(abs(variance) / finance, 6)
    return {
        "model_total_usd": model,
        "finance_total_usd": finance,
        "variance_usd": variance,
        "variance_fraction": variance_fraction,
        "reconciled": variance_fraction <= tolerance,
    }


def unit_economics(billing_rows, measured_gpu_hours, jobs, tokens,
                   finance_total_usd=None):
    """Full unit-economics roll-up for one planning period.

    ``billing_rows`` is a list of billing-row dicts (see
    ``normalize_billing_row``); ``measured_gpu_hours``, ``jobs`` and
    ``tokens`` come from production telemetry and workload logs. Returns
    the billed total, cost per GPU hour on measured utilization, cost per
    job, cost per 1M tokens, a per-provider cost breakdown, and -- when a
    finance total is given -- the reconciliation against it.
    """
    if not isinstance(billing_rows, list) or not billing_rows:
        raise ValueError("billing_rows must be a non-empty list")
    normalized = [normalize_billing_row(row) for row in billing_rows]
    total_billed = round(sum(r["billed_cost_usd"] for r in normalized), 2)
    by_provider = {}
    for row in normalized:
        by_provider[row["provider"]] = round(
            by_provider.get(row["provider"], 0.0) + row["billed_cost_usd"], 2)
    result = {
        "total_billed_usd": total_billed,
        "cost_per_gpu_hour_usd": measured_unit_cost(
            total_billed, measured_gpu_hours),
        "cost_per_job_usd": cost_per_job(total_billed, jobs),
        "cost_per_million_tokens_usd": cost_per_million_tokens(
            total_billed, tokens),
        "cost_by_provider_usd": by_provider,
        "rows": len(normalized),
    }
    if finance_total_usd is not None:
        result["reconciliation"] = reconcile_to_finance(
            total_billed, finance_total_usd)
    return result
