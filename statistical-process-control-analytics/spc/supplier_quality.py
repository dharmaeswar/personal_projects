"""Supplier Quality analytics: risk scoring for BI dashboards.

Turns supplier lot/inspection records into Power BI-ready rows with
defect PPM, on-time rate, overdue CAPA aging and a transparent risk
score, so Supplier Quality can prioritize audits and automation.
All data is synthetic in tests/demo; no real supplier data.
"""
from dataclasses import dataclass


@dataclass
class SupplierRecord:
    supplier: str
    lots_received: int
    lots_rejected: int
    units_inspected: int
    defects: int
    deliveries: int
    on_time_deliveries: int
    open_capas: int
    overdue_capas: int


def defect_ppm(record):
    if record.units_inspected <= 0:
        raise ValueError("units_inspected must be positive")
    return round(record.defects / record.units_inspected * 1_000_000, 1)


def lot_reject_rate(record):
    if record.lots_received <= 0:
        raise ValueError("lots_received must be positive")
    return round(record.lots_rejected / record.lots_received, 4)


def on_time_rate(record):
    if record.deliveries <= 0:
        raise ValueError("deliveries must be positive")
    return round(record.on_time_deliveries / record.deliveries, 4)


def risk_score(record):
    """0-100, higher = riskier. Weighted, explainable components."""
    ppm_component = min(defect_ppm(record) / 5000, 1.0) * 40
    reject_component = min(lot_reject_rate(record) / 0.10, 1.0) * 25
    late_component = (1 - on_time_rate(record)) * 20
    capa_component = min(record.overdue_capas / 5, 1.0) * 15
    return round(ppm_component + reject_component + late_component + capa_component, 1)


def risk_tier(score):
    if score >= 60:
        return "high"
    if score >= 30:
        return "medium"
    return "low"


def dashboard_rows(records):
    """Flat dict rows ready for Power BI / CSV ingest, riskiest first."""
    rows = []
    for r in records:
        score = risk_score(r)
        rows.append({
            "supplier": r.supplier,
            "defect_ppm": defect_ppm(r),
            "lot_reject_rate": lot_reject_rate(r),
            "on_time_rate": on_time_rate(r),
            "open_capas": r.open_capas,
            "overdue_capas": r.overdue_capas,
            "risk_score": score,
            "risk_tier": risk_tier(score),
            "recommended_action": (
                "audit_and_capa_review" if score >= 60
                else "enhanced_monitoring" if score >= 30
                else "routine_monitoring"
            ),
        })
    return sorted(rows, key=lambda x: x["risk_score"], reverse=True)
