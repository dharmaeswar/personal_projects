"""BigQuery-modeled analytics for the member care-operations platform.

These queries run locally against the SQLite store, but each one is
written to mirror the BigQuery operation it stands in for, and the
mapping is stated next to the query:

- risk-band counts  -> BigQuery `COUNTIF` over a `member_risk` table
  partitioned by `enrolled_on`, with `APPROX_QUANTILES` for the score
  distribution.
- throughput       -> BigQuery daily `COUNT` of completed tasks grouped
  by `DATE(completed_at)`, the shape a scheduled BigQuery query would
  write into a `care_ops_daily_throughput` table.
- overdue tasks    -> BigQuery `COUNTIF(due_date < CURRENT_DATE()
  AND status IN ('open','in_progress'))`.

No GCP account, BigQuery, or cloud credential is used here; the module
names the real operation it mirrors and never pretends a cloud run
happened.
"""

from __future__ import annotations

import sqlite3
from datetime import date

RISK_BANDS = (
    ("low", 0, 39),
    ("moderate", 40, 69),
    ("high", 70, 100),
)


def risk_band(score: int) -> str:
    for name, low, high in RISK_BANDS:
        if low <= score <= high:
            return name
    raise ValueError(f"risk_score {score} outside 0-100")


def member_risk_summary(conn: sqlite3.Connection) -> dict:
    """Counts and average risk score per band, plus the overall total.

    Mirrors: SELECT band, COUNT(*), AVG(risk_score) FROM member_risk
    GROUP BY band — a BigQuery aggregation over the members table.
    """
    rows = conn.execute(
        "SELECT risk_score FROM members"
    ).fetchall()
    bands = {name: {"count": 0, "total_score": 0} for name, _, _ in RISK_BANDS}
    for (score,) in rows:
        band = risk_band(score)
        bands[band]["count"] += 1
        bands[band]["total_score"] += score
    summary = {}
    for name, data in bands.items():
        count = data["count"]
        summary[name] = {
            "count": count,
            "average_risk_score": (
                round(data["total_score"] / count, 1) if count else None
            ),
        }
    total = len(rows)
    overall_avg = (
        round(sum(s for (s,) in rows) / total, 1) if total else None
    )
    return {
        "total_members": total,
        "overall_average_risk_score": overall_avg,
        "bands": summary,
    }


def throughput(conn: sqlite3.Connection, days: int = 7, as_of: str | None = None) -> dict:
    """Completed tasks per day over the last `days` days.

    Mirrors: SELECT DATE(completed_at) AS day, COUNT(*) FROM care_tasks
    WHERE status = 'completed' AND DATE(completed_at) >= DATE_SUB(
    CURRENT_DATE(), INTERVAL @days DAY) GROUP BY day ORDER BY day.
    """
    if days < 1 or days > 90:
        raise ValueError("days must be between 1 and 90")
    ref = date.fromisoformat(as_of) if as_of else date.today()
    start = ref.toordinal() - (days - 1)
    rows = conn.execute(
        "SELECT substr(completed_at, 1, 10) AS day, COUNT(*) AS n"
        " FROM care_tasks WHERE status = 'completed'"
        " GROUP BY day ORDER BY day"
    ).fetchall()
    by_day = {day: n for day, n in rows}
    series = []
    for offset in range(days):
        day = date.fromordinal(start + offset).isoformat()
        series.append({"day": day, "completed": by_day.get(day, 0)})
    total = sum(entry["completed"] for entry in series)
    return {
        "days": days,
        "as_of": ref.isoformat(),
        "total_completed": total,
        "daily_average": round(total / days, 2),
        "series": series,
    }


def overdue_tasks(conn: sqlite3.Connection, as_of: str | None = None) -> dict:
    """Open or in-progress tasks whose due date has passed.

    Mirrors: SELECT COUNT(*) FROM care_tasks WHERE due_date <
    CURRENT_DATE() AND status IN ('open', 'in_progress').
    """
    ref = date.fromisoformat(as_of) if as_of else date.today()
    rows = conn.execute(
        "SELECT id, member_id, task_type, status, due_date FROM care_tasks"
        " WHERE due_date < ? AND status IN ('open', 'in_progress')"
        " ORDER BY due_date, id",
        (ref.isoformat(),),
    ).fetchall()
    return {"as_of": ref.isoformat(), "count": len(rows), "tasks": [dict(r) for r in rows]}
