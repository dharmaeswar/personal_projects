"""Campaign effectiveness, churn retention and dashboard semantics.

Added Dec 16, 2026 for the Verizon Data Science Consultant role
(Req R-1102758): marketing campaign effectiveness with A/B testing
and ROI analysis, customer-behavior / churn modeling for Fios and
fixed-wireless style subscribers, Cost of Retention (COR) within
financial guidance, executive dashboards and standardized reporting,
and a LookML-style semantic model for visual-analysis tools.

Honest scope: all data is synthetic and seeded in tests/demos. The
semantic model is a LookML-*style* dict (views, dimensions,
measures) validated in code — it is NOT real Looker, Qlik, LookML,
BigQuery or Vertex AI, and no production BI-tool experience is
claimed. Python standard library only.
"""

from __future__ import annotations

import math
from collections import defaultdict


def ab_test_roi(control: dict, treatment: dict,
                cost_per_retained: float) -> dict:
    """A/B campaign readout: conversion lift, significance, ROI, COR.

    Each arm is ``{"exposed": int, "converted": int, "spend": float}``
    (converted = retained / subscribed). Uses a two-proportion
    z-test. Cost of Retention is treatment spend per *incremental*
    conversion over the control rate; ROI compares the value of
    incremental conversions (at ``cost_per_retained`` value each)
    with treatment spend. A campaign with no incremental
    conversions reports COR as ``None`` instead of dividing by zero.
    """
    for arm in (control, treatment):
        if arm["exposed"] <= 0 or not 0 <= arm["converted"] <= arm["exposed"]:
            raise ValueError(f"invalid arm: {arm}")
    p_c = control["converted"] / control["exposed"]
    p_t = treatment["converted"] / treatment["exposed"]
    pooled = ((control["converted"] + treatment["converted"])
              / (control["exposed"] + treatment["exposed"]))
    se = math.sqrt(pooled * (1 - pooled)
                   * (1 / control["exposed"] + 1 / treatment["exposed"]))
    z = (p_t - p_c) / se if se else 0.0
    incremental = treatment["converted"] - p_c * treatment["exposed"]
    cor = treatment["spend"] / incremental if incremental > 0 else None
    value = incremental * cost_per_retained
    return {
        "control_rate": round(p_c, 6),
        "treatment_rate": round(p_t, 6),
        "lift_pp": round((p_t - p_c) * 100, 4),
        "relative_lift_pct": round((p_t / p_c - 1) * 100, 2) if p_c else None,
        "z_statistic": round(z, 3),
        "significant_95": abs(z) > 1.96,
        "incremental_conversions": round(incremental, 2),
        "cost_of_retention": round(cor, 2) if cor is not None else None,
        "roi": round((value - treatment["spend"]) / treatment["spend"], 4)
               if treatment["spend"] else None,
        "recommendation": ("scale" if z > 1.96 and incremental > 0 else
                           "stop" if z < -1.96 else "keep_testing"),
    }


def churn_risk_segments(customers: list[dict]) -> list[dict]:
    """Segment subscribers by churn risk and retention priority.

    Each customer: ``{"tenure_months", "monthly_revenue",
    "support_contacts_90d", "usage_trend_pct"}``. Risk score is a
    transparent rule (short tenure, falling usage, many support
    contacts), banded high/medium/low. Segments report count,
    revenue at risk and the retention play, ordered by revenue at
    risk so the team works the highest-value saves first.
    """
    def band(c: dict) -> str:
        score = 0
        if c["tenure_months"] < 6:
            score += 2
        elif c["tenure_months"] < 12:
            score += 1
        if c["usage_trend_pct"] <= -20:
            score += 2
        elif c["usage_trend_pct"] < 0:
            score += 1
        if c["support_contacts_90d"] >= 3:
            score += 2
        elif c["support_contacts_90d"] >= 1:
            score += 1
        return "high" if score >= 4 else "medium" if score >= 2 else "low"

    plays = {
        "high": "proactive retention offer + support follow-up",
        "medium": "lifecycle nudge + usage review",
        "low": "standard lifecycle communications",
    }
    grouped: dict[str, list[dict]] = defaultdict(list)
    for customer in customers:
        grouped[band(customer)].append(customer)
    out = []
    for name, rows in grouped.items():
        revenue = sum(r["monthly_revenue"] for r in rows)
        out.append({
            "segment": name,
            "customers": len(rows),
            "monthly_revenue_at_risk": round(revenue, 2),
            "avg_tenure_months": round(
                sum(r["tenure_months"] for r in rows) / len(rows), 1),
            "retention_play": plays[name],
        })
    return sorted(out, key=lambda r: -r["monthly_revenue_at_risk"])


def semantic_model() -> dict:
    """LookML-style semantic model for subscriber campaign reporting.

    One governed definition per measure, so every dashboard (the
    Looker/Qlik-style layer) computes churn rate, conversion and
    COR the same way. Dimensions and measures are plain dicts a BI
    tool spec can be validated against.
    """
    return {
        "view": "subscriber_campaigns",
        "dimensions": {
            "campaign": {"type": "string"},
            "market": {"type": "string"},
            "product": {"type": "string", "values": ["Fios", "FWA"]},
            "tenure_band": {"type": "string",
                            "values": ["0-6m", "6-12m", "12m+"]},
            "event_date": {"type": "date"},
        },
        "measures": {
            "exposed": {"type": "sum", "sql": "exposed"},
            "converted": {"type": "sum", "sql": "converted"},
            "spend": {"type": "sum", "sql": "spend"},
            "conversion_rate": {"type": "number",
                                "sql": "converted / NULLIF(exposed, 0)"},
            "churn_rate": {"type": "number",
                           "sql": "churned / NULLIF(subscribers, 0)"},
            "cost_of_retention": {
                "type": "number",
                "sql": "spend / NULLIF(incremental_conversions, 0)"},
        },
    }


def validate_dashboard_spec(spec: dict, model: dict | None = None) -> list[str]:
    """Validate an executive-dashboard spec against the semantic model.

    Every tile must reference known dimensions/measures and a known
    visualization; unknown fields are listed, never silently
    dropped, so a dashboard cannot ship with a broken metric.
    """
    model = model or semantic_model()
    problems: list[str] = []
    if not spec.get("title"):
        problems.append("dashboard title is required")
    tiles = spec.get("tiles") or []
    if not tiles:
        problems.append("dashboard must have at least one tile")
    for tile in tiles:
        name = tile.get("name", "unnamed tile")
        for dim in tile.get("dimensions") or []:
            if dim not in model["dimensions"]:
                problems.append(f"{name}: unknown dimension {dim}")
        for measure in tile.get("measures") or []:
            if measure not in model["measures"]:
                problems.append(f"{name}: unknown measure {measure}")
        if tile.get("visualization") not in (
                "line", "bar", "single_value", "table", "funnel"):
            problems.append(
                f"{name}: unknown visualization {tile.get('visualization')}")
        if not tile.get("measures"):
            problems.append(f"{name}: at least one measure is required")
    return problems


def executive_summary(ab: dict, segments: list[dict]) -> str:
    """Plain-words readout for marketing/finance partners."""
    top = segments[0] if segments else None
    lines = [
        f"Campaign lift: {ab['lift_pp']} pp "
        f"({'significant' if ab['significant_95'] else 'not significant'} "
        f"at 95%, z={ab['z_statistic']}); recommendation: "
        f"{ab['recommendation']}.",
        f"Incremental conversions: {ab['incremental_conversions']}; "
        f"cost of retention: {ab['cost_of_retention']}; ROI: {ab['roi']}.",
    ]
    if top:
        lines.append(
            f"Largest revenue-at-risk segment: {top['segment']} "
            f"({top['customers']} customers, "
            f"${top['monthly_revenue_at_risk']}/month) — "
            f"{top['retention_play']}.")
    return "\n".join(lines)
