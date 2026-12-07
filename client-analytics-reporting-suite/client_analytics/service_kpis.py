"""Service spares-supply-chain KPIs and executive reporting.

A Business Intelligence Analyst on a services team turns spares-supply-chain
data into the KPIs and executive summary stakeholders actually read: fill
rate, backorder rate, on-time delivery and lead time, by part category and
by month, with the trend, the risks and the opportunities stated in plain
language. All data is synthetic and seeded (random.Random(7)) so every run
produces the same orders. Nothing here uses real KLA data or claims any
affiliation with KLA or any real company.

Planted faults (the validation layer must catch all of them):
  * ORD-0017: fulfilled quantity greater than requested.
  * ORD-0042: actual lead days missing (None).
  * ORD-0103: negative requested quantity.
"""

import csv
import os
import random

MONTHS = ["2026-05", "2026-06", "2026-07", "2026-08", "2026-09", "2026-10"]
CATEGORIES = ["Optics", "Vacuum Pumps", "Robotics", "Sensors",
              "Power Supplies", "Consumables"]
PARTS = {
    "Optics": ["OPT-101", "OPT-102", "OPT-103"],
    "Vacuum Pumps": ["VAC-201", "VAC-202"],
    "Robotics": ["ROB-301", "ROB-302"],
    "Sensors": ["SEN-401", "SEN-402", "SEN-403"],
    "Power Supplies": ["PWR-501", "PWR-502"],
    "Consumables": ["CON-601", "CON-602"],
}


def generate_orders(seed=7):
    """Generate 240 synthetic spares orders, May-Oct 2026, plus 3 bad rows."""
    rng = random.Random(seed)
    orders = []
    n = 1
    for month in MONTHS:
        for _ in range(40):
            category = rng.choice(CATEGORIES)
            requested = rng.randint(1, 20)
            # Most orders fill fully; some short-ship, a few backorder hard.
            roll = rng.random()
            if roll < 0.82:
                fulfilled = requested
            elif roll < 0.94:
                fulfilled = max(0, requested - rng.randint(1, 3))
            else:
                fulfilled = rng.randint(0, max(0, requested - 4))
            promised = rng.choice([3, 5, 7, 10, 14])
            lead = promised + rng.choice([-1, 0, 0, 1, 1, 2, 4])
            orders.append({
                "order_id": f"ORD-{n:04d}",
                "month": month,
                "category": category,
                "part_id": rng.choice(PARTS[category]),
                "requested_qty": requested,
                "fulfilled_qty": fulfilled,
                "promised_days": promised,
                "actual_lead_days": max(1, lead),
            })
            n += 1
    # Planted faults.
    orders[16]["fulfilled_qty"] = orders[16]["requested_qty"] + 5
    orders[41]["actual_lead_days"] = None
    orders[102]["requested_qty"] = -4
    return orders


def validate_orders(orders):
    """Split orders into valid rows and an exception queue.

    A row is invalid when its requested quantity is not a positive number,
    its fulfilled quantity exceeds what was requested, or its lead time is
    missing. Invalid rows are quarantined, never counted in any KPI.
    """
    valid, exceptions = [], []
    for o in orders:
        req, ful = o["requested_qty"], o["fulfilled_qty"]
        if not isinstance(req, int) or req <= 0:
            exceptions.append({"order_id": o["order_id"], "check": "bad_requested_qty",
                               "detail": f"requested_qty={req}"})
        elif not isinstance(ful, int) or ful < 0 or ful > req:
            exceptions.append({"order_id": o["order_id"], "check": "fulfilled_exceeds_requested",
                               "detail": f"requested={req}, fulfilled={ful}"})
        elif o["actual_lead_days"] is None:
            exceptions.append({"order_id": o["order_id"], "check": "missing_lead_days",
                               "detail": "actual_lead_days is missing"})
        else:
            valid.append(o)
    return valid, exceptions


def kpi_by_category(valid):
    """Per-category fill rate, backorder rate, on-time rate, avg lead time."""
    agg = {}
    for o in valid:
        a = agg.setdefault(o["category"], {"orders": 0, "requested": 0,
                                           "fulfilled": 0, "backordered": 0,
                                           "on_time": 0, "lead_days": 0})
        a["orders"] += 1
        a["requested"] += o["requested_qty"]
        a["fulfilled"] += o["fulfilled_qty"]
        if o["fulfilled_qty"] < o["requested_qty"]:
            a["backordered"] += 1
        if o["actual_lead_days"] <= o["promised_days"]:
            a["on_time"] += 1
        a["lead_days"] += o["actual_lead_days"]
    out = []
    for category in sorted(agg):
        a = agg[category]
        out.append({
            "category": category,
            "orders": a["orders"],
            "fill_rate_pct": round(a["fulfilled"] / a["requested"] * 100, 2)
            if a["requested"] else 0.0,
            "backorder_rate_pct": round(a["backordered"] / a["orders"] * 100, 2)
            if a["orders"] else 0.0,
            "on_time_pct": round(a["on_time"] / a["orders"] * 100, 2)
            if a["orders"] else 0.0,
            "avg_lead_days": round(a["lead_days"] / a["orders"], 2)
            if a["orders"] else 0.0,
        })
    return out


def kpi_overall(valid):
    """Overall KPIs plus first-half vs second-half fill-rate trend."""
    if not valid:
        return {"orders": 0, "fill_rate_pct": 0.0, "backorder_rate_pct": 0.0,
                "on_time_pct": 0.0, "avg_lead_days": 0.0,
                "first_half_fill_pct": 0.0, "second_half_fill_pct": 0.0,
                "fill_trend_pp": 0.0}
    requested = sum(o["requested_qty"] for o in valid)
    fulfilled = sum(o["fulfilled_qty"] for o in valid)
    backordered = sum(1 for o in valid
                      if o["fulfilled_qty"] < o["requested_qty"])
    on_time = sum(1 for o in valid
                  if o["actual_lead_days"] <= o["promised_days"])
    months = sorted({o["month"] for o in valid})
    split = (len(months) + 1) // 2
    first, second = set(months[:split]), set(months[split:])

    def _fill(rows):
        req = sum(o["requested_qty"] for o in rows)
        return (sum(o["fulfilled_qty"] for o in rows) / req * 100
                if req else 0.0)

    first_fill = _fill([o for o in valid if o["month"] in first])
    second_fill = _fill([o for o in valid if o["month"] in second])
    return {
        "orders": len(valid),
        "fill_rate_pct": round(fulfilled / requested * 100, 2) if requested else 0.0,
        "backorder_rate_pct": round(backordered / len(valid) * 100, 2),
        "on_time_pct": round(on_time / len(valid) * 100, 2),
        "avg_lead_days": round(
            sum(o["actual_lead_days"] for o in valid) / len(valid), 2),
        "first_half_fill_pct": round(first_fill, 2),
        "second_half_fill_pct": round(second_fill, 2),
        "fill_trend_pp": round(second_fill - first_fill, 2),
    }


def build_executive_summary(overall, by_category, exceptions):
    """Plain-language executive summary: headline, risks, opportunities."""
    lines = ["Service Spares Supply Chain — Executive Summary (May–Oct 2026)",
             "All figures use valid orders only; invalid rows are quarantined "
             "and excluded from every KPI.",
             ""]
    if not overall["orders"]:
        lines.append("Insufficient data — no valid spares orders to report.")
        return "\n".join(lines) + "\n"
    lines.append(
        f"Fill rate {overall['fill_rate_pct']:.2f}% across "
        f"{overall['orders']} orders; on-time delivery "
        f"{overall['on_time_pct']:.2f}%; backorder rate "
        f"{overall['backorder_rate_pct']:.2f}%; average lead time "
        f"{overall['avg_lead_days']:.2f} days.")
    direction = ("improved" if overall["fill_trend_pp"] >= 0 else "fell")
    lines.append(
        f"Trend: fill rate {direction} by "
        f"{abs(overall['fill_trend_pp']):.2f} percentage points from the "
        f"first half ({overall['first_half_fill_pct']:.2f}%) to the second "
        f"half ({overall['second_half_fill_pct']:.2f}%) of the period.")
    worst = min(by_category, key=lambda r: r["fill_rate_pct"])
    best = max(by_category, key=lambda r: r["fill_rate_pct"])
    lines.append(
        f"Strongest category: {best['category']} at "
        f"{best['fill_rate_pct']:.2f}% fill and "
        f"{best['on_time_pct']:.2f}% on-time. Weakest: {worst['category']} at "
        f"{worst['fill_rate_pct']:.2f}% fill with a "
        f"{worst['backorder_rate_pct']:.2f}% backorder rate.")
    at_risk = [r for r in by_category if r["fill_rate_pct"] < 90.0]
    if at_risk:
        names = ", ".join(f"{r['category']} ({r['fill_rate_pct']:.2f}%)"
                          for r in at_risk)
        lines.append(
            f"Risks: fill rate below 90% in {names} — review safety stock "
            "and supplier lead times there first.")
    else:
        lines.append("Risks: no category falls below a 90% fill rate.")
    if overall["on_time_pct"] < 60.0:
        lines.append(
            f"Risks: on-time delivery is only "
            f"{overall['on_time_pct']:.2f}% — average lead time "
            f"{overall['avg_lead_days']:.2f} days runs past promised dates "
            "on more than half of orders, so lead-time promises need "
            "re-setting or supplier follow-up.")
    lines.append(
        "Opportunity: the categories with the longest lead times are the "
        "best candidates for planning and process improvements, since "
        "shorter lead times lift both fill rate and on-time delivery.")
    lines.append(
        f"Data quality: {len(exceptions)} invalid orders quarantined "
        "(over-fulfilled, missing lead time, or bad quantity) and excluded "
        "from every figure above.")
    return "\n".join(lines) + "\n"


def write_outputs(out_dir, by_category, summary):
    """Write service_kpis.csv and service_executive_summary.txt."""
    os.makedirs(out_dir, exist_ok=True)
    kpi_path = os.path.join(out_dir, "service_kpis.csv")
    fields = ["category", "orders", "fill_rate_pct", "backorder_rate_pct",
              "on_time_pct", "avg_lead_days"]
    with open(kpi_path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        for row in by_category:
            w.writerow({k: row[k] for k in fields})
    summary_path = os.path.join(out_dir, "service_executive_summary.txt")
    with open(summary_path, "w") as f:
        f.write(summary)
    return ["service_kpis.csv", "service_executive_summary.txt"]
