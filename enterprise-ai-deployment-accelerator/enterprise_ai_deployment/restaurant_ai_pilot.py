"""Synthetic restaurant AI pilot: data pipeline, forecast, API, release gate.

Local deterministic model of an Applied AI Engineer I workflow. No real
restaurant, customer, Databricks, Azure, MLflow, or model service is used.
"""
from dataclasses import dataclass
from statistics import mean

@dataclass(frozen=True)
class Order:
    store_id: str
    day: int
    units: int
    prep_minutes: float
    channel: str

def validate_orders(rows):
    valid, rejected = [], []
    for row in rows:
        reasons = []
        if not row.store_id: reasons.append("missing store_id")
        if row.day < 0: reasons.append("negative day")
        if row.units < 0: reasons.append("negative units")
        if row.prep_minutes <= 0: reasons.append("nonpositive prep_minutes")
        if row.channel not in {"carryout", "delivery", "drive_thru"}: reasons.append("unknown channel")
        (rejected if reasons else valid).append((row, reasons) if reasons else row)
    return valid, rejected

def feature_rows(orders):
    by_store = {}
    for order in orders:
        by_store.setdefault(order.store_id, []).append(order)
    features = []
    for store_id, rows in sorted(by_store.items()):
        rows = sorted(rows, key=lambda r: r.day)
        features.append({
            "store_id": store_id,
            "days": len(rows),
            "mean_units": round(mean(r.units for r in rows), 2),
            "mean_prep_minutes": round(mean(r.prep_minutes for r in rows), 2),
            "delivery_share": round(sum(r.channel == "delivery" for r in rows) / len(rows), 3),
            "last_units": rows[-1].units,
        })
    return features

def forecast_units(orders, store_id):
    rows = sorted([r for r in orders if r.store_id == store_id], key=lambda r: r.day)
    if len(rows) < 3:
        raise ValueError("need at least 3 days")
    recent = [r.units for r in rows[-3:]]
    trend = (recent[-1] - recent[0]) / 2
    return max(0, round(mean(recent) + trend))

def pilot_gate(metrics):
    checks = {
        "data_quality": metrics["valid_share"] >= 0.95,
        "forecast_error": metrics["mape"] <= 0.20,
        "latency": metrics["p95_latency_ms"] <= 500,
        "privacy": metrics["pii_findings"] == 0,
        "monitoring": bool(metrics["monitoring_enabled"]),
        "rollback": bool(metrics["rollback_ready"]),
    }
    return {"ready": all(checks.values()), "checks": checks,
            "blockers": [name for name, ok in checks.items() if not ok]}

def dispatch(method, path, payload, orders):
    if (method, path) == ("GET", "/health"):
        return 200, {"status": "ok", "orders": len(orders)}
    if (method, path) == ("POST", "/forecast"):
        store_id = payload.get("store_id")
        if not store_id:
            return 422, {"error": "store_id required"}
        try:
            return 200, {"store_id": store_id, "forecast_units": forecast_units(orders, store_id)}
        except ValueError as exc:
            return 422, {"error": str(exc)}
    if (method, path) == ("GET", "/features"):
        return 200, {"features": feature_rows(orders)}
    return 404, {"error": "not found"}

def seeded_orders():
    return [
        Order("DET-01", d, 100 + d * 4, 11.0 + d * 0.2, "carryout" if d % 2 else "delivery")
        for d in range(7)
    ] + [Order("DET-02", d, 80 + d * 2, 13.0, "drive_thru") for d in range(7)]
