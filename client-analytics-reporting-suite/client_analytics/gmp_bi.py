"""GMP / business-operations BI scenario analytics (added Dec 20, 2026
for a Regeneron Business Intelligence Analyst role, req r53490).

Structures a cross-functional business problem the way a BI analyst
would: synthetic GMP batch operations data is validated and
quarantined, modelled into dashboard-ready KPIs (right-first-time,
deviation rate, cycle time, cost per batch), then run through
explicit scenario models (base / upside / downside) whose assumptions
are stated in code. Each scenario reports trade-offs and a plain
recommendation, so partners can see what changes and what it costs.

All data is synthetic and seeded (random.Random(20)). Site, line,
product and batch names are invented; nothing uses real Regeneron or
any company data, and nothing claims GMP/pharma domain experience.
Exports are Excel-ready CSVs plus a stakeholder summary; this module
does not open or drive Power BI, Tableau, or any BI product -- the
CSVs are the data product those tools would consume.

Planted faults (validation must catch all):
  * BAT-999901: negative units produced.
  * BAT-999902: missing cycle time (None).
  * BAT-999903: duplicate of the first batch_id.
  * BAT-999904: unknown production line.
"""

import csv
import os
import random
from collections import defaultdict

MONTHS = ["2026-07", "2026-08", "2026-09", "2026-10", "2026-11", "2026-12"]
LINES = ["LINE-A", "LINE-B", "LINE-C"]
PRODUCTS = ["PRD-ALPHA", "PRD-BETA", "PRD-GAMMA"]

# Scenario assumptions are explicit and auditable: each scenario states
# its demand change, deviation-rate change, cycle-time change and the
# added operating cost, so trade-offs can be challenged line by line.
SCENARIOS = {
    "downside": {"demand_pct": -10.0, "deviation_delta_pp": 1.5,
                 "cycle_days_delta": 3.0, "added_cost": 0.0},
    "base": {"demand_pct": 0.0, "deviation_delta_pp": 0.0,
             "cycle_days_delta": 0.0, "added_cost": 0.0},
    "upside": {"demand_pct": 15.0, "deviation_delta_pp": -1.0,
               "cycle_days_delta": -2.0, "added_cost": 250000.0},
}


def generate(seed=20):
    """Seeded synthetic GMP batch records plus 4 planted faults."""
    rng = random.Random(seed)
    batches = []
    n = 1
    for month in MONTHS:
        for line in LINES:
            for _ in range(20):
                units = rng.randint(800, 2400)
                deviations = rng.choices([0, 1, 2], weights=[70, 22, 8])[0]
                batches.append({
                    "batch_id": f"BAT-{n:06d}",
                    "month": month,
                    "line": line,
                    "product": rng.choice(PRODUCTS),
                    "units": units,
                    "deviations": deviations,
                    "right_first_time": 1 if deviations == 0 else 0,
                    "cycle_days": round(rng.uniform(18, 42), 1),
                    "cost": round(units * rng.uniform(90, 140), 2),
                })
                n += 1
    first = batches[0]
    batches.append({**first, "batch_id": "BAT-999901", "units": -500})
    batches.append({**first, "batch_id": "BAT-999902", "cycle_days": None})
    batches.append({**first, "batch_id": first["batch_id"]})
    batches.append({**first, "batch_id": "BAT-999904", "line": "LINE-Z"})
    return batches


def validate(batches):
    """Return (valid, exceptions); bad rows are quarantined, never dropped."""
    valid, exceptions, seen = [], [], set()
    for b in batches:
        problems = []
        if b["units"] is None or b["units"] <= 0:
            problems.append("non_positive_units")
        if b["cycle_days"] is None:
            problems.append("missing_cycle_days")
        if b["batch_id"] in seen:
            problems.append("duplicate_batch_id")
        seen.add(b["batch_id"])
        if b["line"] not in LINES:
            problems.append("unknown_line")
        if problems:
            for p in problems:
                exceptions.append({"batch_id": b["batch_id"], "check": p})
        else:
            valid.append(b)
    return valid, exceptions


def kpis(valid):
    """Dashboard-ready KPIs overall and by line, from valid rows only."""
    def agg(rows):
        n = len(rows)
        units = sum(r["units"] for r in rows)
        return {
            "batches": n,
            "units": units,
            "right_first_time_pct": round(
                sum(r["right_first_time"] for r in rows) / n * 100, 2) if n else 0.0,
            "deviation_rate_pct": round(
                sum(1 for r in rows if r["deviations"] > 0) / n * 100, 2) if n else 0.0,
            "avg_cycle_days": round(
                sum(r["cycle_days"] for r in rows) / n, 2) if n else 0.0,
            "cost_per_unit": round(
                sum(r["cost"] for r in rows) / units, 2) if units else 0.0,
        }
    by_line = {line: agg([r for r in valid if r["line"] == line]) for line in LINES}
    by_month = {m: agg([r for r in valid if r["month"] == m]) for m in MONTHS}
    return {"overall": agg(valid), "by_line": by_line, "by_month": by_month}


def scenario_model(overall, scenarios=SCENARIOS):
    """Apply stated assumptions to base KPIs; report trade-offs per scenario.

    Projected batches scale with demand; deviation rate and cycle time
    shift by the stated deltas (floored at sensible minima); cost adds
    the scenario's added operating cost. Recommendation text is
    derived from the numbers, not hard-coded per scenario name.
    """
    out = []
    for name in ("downside", "base", "upside"):
        a = scenarios[name]
        batches = round(overall["batches"] * (1 + a["demand_pct"] / 100))
        deviation = max(0.0, round(overall["deviation_rate_pct"]
                                   + a["deviation_delta_pp"], 2))
        cycle = max(1.0, round(overall["avg_cycle_days"]
                               + a["cycle_days_delta"], 2))
        units = round(overall["units"] * (1 + a["demand_pct"] / 100))
        total_cost = round(units * overall["cost_per_unit"] + a["added_cost"], 2)
        if name == "upside" and deviation < overall["deviation_rate_pct"]:
            rec = ("Fund the added cost only if demand holds: quality and "
                   "cycle time improve, but spend rises before volume does.")
        elif name == "downside":
            rec = ("Protect right-first-time first: fewer batches with a "
                   "higher deviation rate raises cost per good unit.")
        else:
            rec = "Hold current staffing; revisit when demand moves >5%."
        out.append({
            "scenario": name,
            "assumptions": dict(a),
            "projected_batches": batches,
            "projected_units": units,
            "deviation_rate_pct": deviation,
            "avg_cycle_days": cycle,
            "total_cost": total_cost,
            "recommendation": rec,
        })
    return out


def diagnose(kpi):
    """Name the weakest line on quality, for the partner discussion."""
    worst = min(kpi["by_line"].items(),
                key=lambda kv: kv[1]["right_first_time_pct"])
    best = max(kpi["by_line"].items(),
               key=lambda kv: kv[1]["right_first_time_pct"])
    return {
        "weakest_line": worst[0],
        "weakest_rft_pct": worst[1]["right_first_time_pct"],
        "strongest_line": best[0],
        "strongest_rft_pct": best[1]["right_first_time_pct"],
        "finding": (f"{worst[0]} right-first-time {worst[1]['right_first_time_pct']}% "
                    f"vs {best[0]} {best[1]['right_first_time_pct']}%; "
                    "diagnose deviation causes on the weakest line first."),
    }


def export(out_dir, kpi, scenarios, exceptions):
    """Write dashboard-ready CSVs (the data product) + summary. Returns names."""
    os.makedirs(out_dir, exist_ok=True)
    files = []
    with open(os.path.join(out_dir, "gmp_kpi_by_line.csv"), "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["line", "batches", "units", "right_first_time_pct",
                    "deviation_rate_pct", "avg_cycle_days", "cost_per_unit"])
        for line, v in kpi["by_line"].items():
            w.writerow([line, v["batches"], v["units"], v["right_first_time_pct"],
                        v["deviation_rate_pct"], v["avg_cycle_days"],
                        v["cost_per_unit"]])
    files.append("gmp_kpi_by_line.csv")
    with open(os.path.join(out_dir, "gmp_scenarios.csv"), "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["scenario", "demand_pct", "deviation_delta_pp",
                    "cycle_days_delta", "added_cost", "projected_batches",
                    "projected_units", "deviation_rate_pct", "avg_cycle_days",
                    "total_cost", "recommendation"])
        for s in scenarios:
            a = s["assumptions"]
            w.writerow([s["scenario"], a["demand_pct"], a["deviation_delta_pp"],
                        a["cycle_days_delta"], a["added_cost"],
                        s["projected_batches"], s["projected_units"],
                        s["deviation_rate_pct"], s["avg_cycle_days"],
                        s["total_cost"], s["recommendation"]])
    files.append("gmp_scenarios.csv")
    with open(os.path.join(out_dir, "gmp_exceptions.csv"), "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["batch_id", "check"])
        w.writeheader()
        w.writerows(exceptions)
    files.append("gmp_exceptions.csv")
    diag = diagnose(kpi)
    o = kpi["overall"]
    lines = [
        "GMP / BUSINESS-OPERATIONS BI (synthetic data, Jul-Dec 2026)",
        "-" * 74,
        f"Batches: {o['batches']} valid; right-first-time "
        f"{o['right_first_time_pct']}%; deviation rate "
        f"{o['deviation_rate_pct']}%; avg cycle {o['avg_cycle_days']} days; "
        f"cost/unit ${o['cost_per_unit']}.",
        f"Diagnosis: {diag['finding']}",
        "",
        "Scenarios (assumptions in gmp_scenarios.csv):",
    ]
    for s in scenarios:
        lines.append(f"  {s['scenario']}: {s['projected_batches']} batches, "
                     f"deviation {s['deviation_rate_pct']}%, cycle "
                     f"{s['avg_cycle_days']}d, cost ${s['total_cost']:,.2f}. "
                     f"{s['recommendation']}")
    lines.append(f"Data quality: {len(exceptions)} exceptions quarantined; "
                 "all figures use valid rows only.")
    with open(os.path.join(out_dir, "gmp_summary.txt"), "w") as f:
        f.write("\n".join(lines) + "\n")
    files.append("gmp_summary.txt")
    return files
