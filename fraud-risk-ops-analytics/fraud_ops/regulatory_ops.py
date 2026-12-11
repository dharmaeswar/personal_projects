"""Marketplace regulatory-operations analytics.

The reporting layer a Regulatory Operations Analytics team runs for
Financial Crimes and Seller Verification operations: case and alert
volumes, review outcomes, team throughput, alert quality, time to
resolution, operational forecasts for staffing and capacity planning,
and a SQL metrics layer partners can self-serve from.

All data is synthetic and seeded. No real marketplace, seller, buyer or
payments data is used, and nothing here is a claim about any real
company. Confirmed/cleared outcomes are seeded labels for measuring
alert quality, not findings about any real person.
"""

from __future__ import annotations

import json
import math
import random
import sqlite3
import statistics
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import date, timedelta

QUEUES = ("seller_verification", "financial_crimes", "sanctions_screening")
OUTCOMES = ("confirmed", "cleared", "escalated", "pending")
# Seeded daily base volume and confirmed-outcome rate per queue.
_QUEUE_BASE = {"seller_verification": 46.0, "financial_crimes": 28.0,
               "sanctions_screening": 12.0}
_QUEUE_CONFIRM = {"seller_verification": 0.18, "financial_crimes": 0.34,
                  "sanctions_screening": 0.09}
_WEEKDAY_FACTOR = (1.12, 1.08, 1.04, 1.0, 0.92, 0.62, 0.55)  # Mon..Sun


@dataclass(frozen=True)
class RegCase:
    case_id: str
    queue: str
    alert_source: str
    opened: date
    outcome: str            # confirmed / cleared / escalated / pending
    hours_to_resolve: float | None   # None while pending
    reviewer: str


def generate_cases(days: int = 84, seed: int = 6207,
                   start: date = date(2026, 9, 14)) -> list[RegCase]:
    """Seeded synthetic regulatory-operations cases over `days` days."""
    rng = random.Random(seed)
    cases: list[RegCase] = []
    n = 0
    for d in range(days):
        day = start + timedelta(days=d)
        trend = 1.0 + 0.0025 * d          # slow volume growth
        for queue in QUEUES:
            mean = _QUEUE_BASE[queue] * _WEEKDAY_FACTOR[day.weekday()] * trend
            volume = max(0, round(rng.gauss(mean, math.sqrt(mean))))
            for _ in range(volume):
                n += 1
                r = rng.random()
                if r < _QUEUE_CONFIRM[queue]:
                    outcome = "confirmed"
                elif r < _QUEUE_CONFIRM[queue] + 0.08:
                    outcome = "escalated"
                elif r < 0.93:
                    outcome = "cleared"
                else:
                    outcome = "pending"
                hours = None if outcome == "pending" else round(
                    rng.lognormvariate(math.log(9.0), 0.7), 2)
                cases.append(RegCase(
                    case_id=f"REG-{n:05d}", queue=queue,
                    alert_source=rng.choice(
                        ("rule_alert", "model_alert", "manual_referral",
                         "partner_referral")),
                    opened=day, outcome=outcome, hours_to_resolve=hours,
                    reviewer=f"rev-{rng.randint(1, 14):02d}"))
    return cases


def daily_volumes(cases: list[RegCase]) -> list[dict]:
    """Case volume per opened date and queue (the core reporting grain)."""
    counts = Counter((c.opened, c.queue) for c in cases)
    return [{"date": d.isoformat(), "queue": q, "cases": counts[(d, q)]}
            for (d, q) in sorted(counts)]


def queue_metrics(cases: list[RegCase]) -> list[dict]:
    """Per-queue volume, outcomes, alert quality, TTR and throughput."""
    by_queue: dict[str, list[RegCase]] = defaultdict(list)
    for c in cases:
        by_queue[c.queue].append(c)
    rows = []
    for queue in sorted(by_queue):
        group = by_queue[queue]
        resolved = [c for c in group if c.outcome != "pending"]
        confirmed = sum(1 for c in resolved if c.outcome == "confirmed")
        days = len({c.opened for c in group}) or 1
        reviewer_days = len({(c.reviewer, c.opened) for c in resolved}) or 1
        rows.append({
            "queue": queue,
            "cases": len(group),
            "resolved": len(resolved),
            "pending": len(group) - len(resolved),
            "outcome_mix": {o: round(
                sum(1 for c in group if c.outcome == o) / len(group), 4)
                for o in OUTCOMES},
            # Alert quality: share of resolved reviews that confirmed.
            "alert_quality_confirmed_rate": round(
                confirmed / len(resolved), 4) if resolved else 0.0,
            "median_hours_to_resolve": round(statistics.median(
                [c.hours_to_resolve for c in resolved]), 2) if resolved else None,
            "cases_per_day": round(len(group) / days, 2),
            "throughput_per_reviewer_day": round(
                len(resolved) / reviewer_days, 2),
        })
    return rows


def forecast_volumes(cases: list[RegCase], horizon: int = 14,
                     train_days: int = 28) -> list[dict]:
    """Weekday-aware operational forecast per queue.

    For each queue: mean volume by weekday over the trailing
    `train_days`, scaled by the trend ratio (last half vs first half of
    the training window, clipped to [0.8, 1.25] so one noisy week
    cannot swing staffing). Simple and auditable on purpose: an ops
    leader can recompute every number by hand.
    """
    if not cases:
        return []
    last = max(c.opened for c in cases)
    daily: dict[tuple[date, str], int] = Counter(
        (c.opened, c.queue) for c in cases)
    out = []
    for queue in sorted({c.queue for c in cases}):
        train = [(last - timedelta(days=train_days - 1 - i),
                  daily.get((last - timedelta(days=train_days - 1 - i), queue), 0))
                 for i in range(train_days)]
        half = train_days // 2
        first = sum(v for _, v in train[:half]) / half
        second = sum(v for _, v in train[half:]) / (train_days - half)
        trend = min(1.25, max(0.8, second / first)) if first else 1.0
        by_weekday: dict[int, list[int]] = defaultdict(list)
        for day, vol in train:
            by_weekday[day.weekday()].append(vol)
        weekday_mean = {w: sum(v) / len(v) for w, v in by_weekday.items()}
        overall = sum(v for _, v in train) / train_days
        for h in range(1, horizon + 1):
            day = last + timedelta(days=h)
            base = weekday_mean.get(day.weekday(), overall)
            out.append({"date": day.isoformat(), "queue": queue,
                        "forecast_cases": round(base * trend, 1),
                        "trend_factor": round(trend, 4)})
    return sorted(out, key=lambda r: (r["date"], r["queue"]))


def backtest_forecast(cases: list[RegCase], holdout_days: int = 14) -> dict:
    """Hold out the last `holdout_days`; report forecast MAPE per queue."""
    if not cases:
        return {"holdout_days": holdout_days, "mape_by_queue": {}}
    last = max(c.opened for c in cases)
    cutoff = last - timedelta(days=holdout_days)
    train = [c for c in cases if c.opened <= cutoff]
    actual = Counter((c.opened, c.queue) for c in cases if c.opened > cutoff)
    errors: dict[str, list[float]] = defaultdict(list)
    for row in forecast_volumes(train, horizon=holdout_days):
        act = actual.get((date.fromisoformat(row["date"]), row["queue"]), 0)
        if act > 0:
            errors[row["queue"]].append(
                abs(row["forecast_cases"] - act) / act)
    return {"holdout_days": holdout_days,
            "mape_by_queue": {q: round(sum(e) / len(e), 4)
                              for q, e in sorted(errors.items())}}


def capacity_plan(forecast: list[dict], cases_per_reviewer_day: float,
                  current_reviewers: dict[str, int]) -> list[dict]:
    """Reviewers required per queue/day and the backlog if understaffed."""
    if cases_per_reviewer_day <= 0:
        raise ValueError("cases_per_reviewer_day must be positive")
    rows, backlog = [], defaultdict(float)
    for row in sorted(forecast, key=lambda r: (r["date"], r["queue"])):
        required = math.ceil(row["forecast_cases"] / cases_per_reviewer_day)
        staffed = current_reviewers.get(row["queue"], 0)
        shortfall = max(0.0, row["forecast_cases"]
                        - staffed * cases_per_reviewer_day)
        backlog[row["queue"]] += shortfall
        rows.append({**row, "required_reviewers": required,
                     "staffed_reviewers": staffed,
                     "reviewer_gap": required - staffed,
                     "projected_backlog_cases": round(backlog[row["queue"]], 1)})
    return rows


def sql_metrics(cases: list[RegCase]) -> dict:
    """Load cases into SQLite and answer partner questions in plain SQL.

    This is the self-serve layer: documented queries over one trusted
    table instead of repeatable one-off data requests.
    """
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE reg_cases (case_id TEXT, queue TEXT, "
                 "alert_source TEXT, opened TEXT, outcome TEXT, "
                 "hours_to_resolve REAL, reviewer TEXT)")
    conn.executemany(
        "INSERT INTO reg_cases VALUES (?,?,?,?,?,?,?)",
        [(c.case_id, c.queue, c.alert_source, c.opened.isoformat(),
          c.outcome, c.hours_to_resolve, c.reviewer) for c in cases])
    daily = conn.execute(
        "SELECT opened, queue, COUNT(*) FROM reg_cases "
        "GROUP BY opened, queue ORDER BY opened, queue").fetchall()
    outcomes = conn.execute(
        "SELECT queue, outcome, COUNT(*) FROM reg_cases "
        "GROUP BY queue, outcome ORDER BY queue, outcome").fetchall()
    quality = conn.execute(
        "SELECT queue, COUNT(*), "
        "SUM(CASE WHEN outcome='confirmed' THEN 1 ELSE 0 END), "
        "ROUND(AVG(hours_to_resolve), 2) FROM reg_cases "
        "WHERE outcome != 'pending' GROUP BY queue ORDER BY queue").fetchall()
    conn.close()
    return {
        "daily_volume_rows": len(daily),
        "outcome_rows": [{"queue": q, "outcome": o, "cases": n}
                         for q, o, n in outcomes],
        "alert_quality_sql": [
            {"queue": q, "resolved": n, "confirmed": conf,
             "confirmed_rate": round(conf / n, 4) if n else 0.0,
             "avg_hours_to_resolve": avg}
            for q, n, conf, avg in quality],
    }


def metric_definitions() -> list[dict]:
    """Documented metric definitions (the dashboard/reporting contract)."""
    return [
        {"metric": "case_volume", "grain": "opened date x queue",
         "definition": "Cases opened, by queue (seller verification, "
                       "financial crimes, sanctions screening)."},
        {"metric": "alert_quality_confirmed_rate", "grain": "queue",
         "definition": "Confirmed outcomes / resolved reviews; pending "
                       "cases excluded so quality is never diluted."},
        {"metric": "median_hours_to_resolve", "grain": "queue",
         "definition": "Median hours from open to outcome, resolved only."},
        {"metric": "throughput_per_reviewer_day", "grain": "queue",
         "definition": "Resolved cases / distinct reviewer-days."},
        {"metric": "forecast_cases", "grain": "future date x queue",
         "definition": "Trailing-28-day weekday mean x clipped trend "
                       "ratio; backtested on a 14-day holdout (MAPE)."},
        {"metric": "required_reviewers", "grain": "future date x queue",
         "definition": "Ceiling of forecast cases / cases per reviewer "
                       "per day; gap vs staffed reviewers drives backlog."},
    ]


def regulatory_report(cases: list[RegCase]) -> dict:
    forecast = forecast_volumes(cases, horizon=14)
    return {
        "cases": len(cases),
        "queues": queue_metrics(cases),
        "forecast_14d_total_cases": round(
            sum(r["forecast_cases"] for r in forecast), 1),
        "backtest": backtest_forecast(cases),
        "capacity_peak_gap": max(
            (r["reviewer_gap"] for r in capacity_plan(
                forecast, cases_per_reviewer_day=18.0,
                current_reviewers={"seller_verification": 3,
                                   "financial_crimes": 2,
                                   "sanctions_screening": 1})), default=0),
        "sql": sql_metrics(cases),
        "metric_definitions": metric_definitions(),
    }


if __name__ == "__main__":
    print(json.dumps(regulatory_report(generate_cases()), indent=2))
