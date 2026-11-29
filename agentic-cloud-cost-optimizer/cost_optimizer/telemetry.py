"""Telemetry ingest and utilisation analysis (synthetic utilisation samples)."""

from __future__ import annotations


def validate_sample(sample):
    """Return a list of validation errors for one telemetry sample."""
    if not isinstance(sample, dict):
        return ["sample is not an object"]
    errors = []
    for field in ("resource_id", "timestamp"):
        if not sample.get(field):
            errors.append("missing " + field)
    for field in ("cpu_pct", "mem_pct"):
        value = sample.get(field)
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            errors.append(field + " must be a number")
        elif not 0 <= value <= 100:
            errors.append(field + " must be between 0 and 100")
    requests = sample.get("requests")
    if requests is not None and (isinstance(requests, bool)
                                 or not isinstance(requests, (int, float))
                                 or requests < 0):
        errors.append("requests must be a non-negative number")
    return errors


def ingest(samples):
    """Split telemetry samples into accepted and quarantined with reasons."""
    accepted, quarantined = [], []
    for sample in samples:
        errors = validate_sample(sample)
        if errors:
            quarantined.append({"sample": sample, "reasons": errors})
        else:
            accepted.append(sample)
    return {"accepted": accepted, "quarantined": quarantined}


def average_utilisation(samples):
    """Mean CPU / memory utilisation per resource, with sample counts."""
    grouped = {}
    for sample in samples:
        entry = grouped.setdefault(sample["resource_id"], {"cpu": [], "mem": []})
        entry["cpu"].append(sample["cpu_pct"])
        entry["mem"].append(sample["mem_pct"])
    out = {}
    for resource_id, values in grouped.items():
        out[resource_id] = {
            "avg_cpu_pct": round(sum(values["cpu"]) / len(values["cpu"]), 2),
            "avg_mem_pct": round(sum(values["mem"]) / len(values["mem"]), 2),
            "samples": len(values["cpu"]),
        }
    return out


def find_underutilised(samples, cpu_max=20.0, mem_max=30.0, min_samples=3):
    """Resources whose average CPU and memory are both below the thresholds.

    A resource only qualifies with at least ``min_samples`` samples, so a
    single quiet hour cannot flag a whole service.
    """
    under = []
    for resource_id, stats in average_utilisation(samples).items():
        if (stats["samples"] >= min_samples
                and stats["avg_cpu_pct"] < cpu_max
                and stats["avg_mem_pct"] < mem_max):
            under.append({"resource_id": resource_id, **stats})
    return sorted(under, key=lambda item: item["avg_cpu_pct"])


def cost_per_transaction(total_cost_usd, transactions):
    """Unit cost for one transaction/activation; None when there are none."""
    if transactions is None or transactions <= 0:
        return None
    return round(total_cost_usd / transactions, 6)
