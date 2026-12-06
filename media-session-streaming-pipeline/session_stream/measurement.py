"""Daily measurement aggregates and the BigQuery / GCP mapping.

The JD's analytics half is measurement: turn the gold session fact and the
CDN delivery report into the daily numbers a product / BI team reads —
sessions, unique viewers, watch time, error and rebuffer rates, ad-break
completion — as a dashboard-ready CSV plus a JSON summary.

The JD prefers Google Cloud Platform, so this module also emits the
BigQuery DDL for the gold tables (``fact_session`` and the 15-minute
tumbling aggregates) as a config artifact: ``CREATE TABLE ... PARTITION
BY DATE`` with the same columns the local Parquet gold tables carry.
Nothing here calls a GCP API; the DDL is the definition a BigQuery
load job would run, the same way the rest of the project mirrors Spark
operations locally with pandas.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import pandas as pd

_IDENTIFIER = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")

# BigQuery types for the gold-table columns this project writes.
GOLD_FACT_COLUMNS = [
    ("session_id", "STRING"),
    ("user_id", "STRING"),
    ("title_id", "STRING"),
    ("title_key", "STRING"),
    ("title_name", "STRING"),
    ("genre", "STRING"),
    ("device", "STRING"),
    ("region", "STRING"),
    ("app", "STRING"),
    ("session_start", "TIMESTAMP"),
    ("session_end", "TIMESTAMP"),
    ("duration_seconds", "FLOAT64"),
    ("event_count", "INT64"),
    ("max_playhead_seconds", "FLOAT64"),
    ("error_count", "INT64"),
    ("date_key", "STRING"),
]

GOLD_AGG_COLUMNS = [
    ("window_start", "TIMESTAMP"),
    ("title_id", "STRING"),
    ("plays", "INT64"),
    ("distinct_sessions", "INT64"),
    ("avg_bitrate_kbps", "FLOAT64"),
    ("error_count", "INT64"),
]


def daily_measurement(sessions: pd.DataFrame, events: pd.DataFrame,
                      cdn_report: dict | None = None) -> dict:
    """Build one measurement summary per session-start date.

    ``sessions`` is the sessionized gold frame from ``streaming.sessionize``;
    ``events`` is the cleansed event frame from ``streaming.to_frame``.
    Returns ``{date: {metric: value}}``. Empty inputs return ``{}``.
    """
    if sessions.empty or events.empty:
        return {}
    s = sessions.copy()
    s["session_start"] = pd.to_datetime(s["session_start"], utc=True)
    s["event_date"] = s["session_start"].dt.strftime("%Y-%m-%d")
    e = events.copy()
    e["event_ts"] = pd.to_datetime(e["event_ts"], utc=True)
    e["event_date"] = e["event_ts"].dt.strftime("%Y-%m-%d")
    out: dict[str, dict] = {}
    for date, day in s.groupby("event_date"):
        day_events = e[e["event_date"] == date]
        ad_starts = int((day_events["event_type"] == "ad_start").sum())
        ad_ends = int((day_events["event_type"] == "ad_end").sum())
        total_seconds = float(day["duration_seconds"].sum())
        out[date] = {
            "sessions": int(len(day)),
            "unique_viewers": int(day["user_id"].nunique()),
            "total_watch_minutes": round(total_seconds / 60, 2),
            "avg_session_seconds": round(float(day["duration_seconds"].mean()), 1),
            "error_rate": round(float(day["error_count"].sum())
                                / max(int(day["event_count"].sum()), 1), 4),
            "sessions_with_errors": int((day["error_count"] > 0).sum()),
            "ad_starts": ad_starts,
            "ad_ends": ad_ends,
            "ad_completion_rate": round(ad_ends / ad_starts, 4) if ad_starts else None,
        }
    if cdn_report:
        for date in out:
            out[date]["cache_hit_ratio"] = cdn_report.get("cache_hit_ratio")
            out[date]["total_rebuffer_seconds"] = cdn_report.get(
                "total_rebuffer_seconds")
            out[date]["worst_pop"] = cdn_report.get("worst_pop")
    return out


def measurement_rows(summary: dict) -> pd.DataFrame:
    """Flatten a daily summary into dashboard-ready (date, metric, value) rows."""
    rows = []
    for date in sorted(summary):
        for metric, value in summary[date].items():
            rows.append({"event_date": date, "metric": metric, "value": value})
    return pd.DataFrame(rows, columns=["event_date", "metric", "value"])


def bigquery_ddl(dataset: str, table: str,
                 columns: list[tuple[str, str]],
                 partition_column: str | None = None) -> str:
    """Emit BigQuery DDL for a gold table (config artifact, no GCP call).

    ``columns`` is a list of ``(name, BigQuery type)`` pairs. Raises
    ``ValueError`` on an invalid dataset, table, column name or type so a
    bad definition fails before it is ever handed to a load job.
    """
    if not _IDENTIFIER.match(dataset):
        raise ValueError(f"invalid BigQuery dataset: {dataset!r}")
    if not _IDENTIFIER.match(table):
        raise ValueError(f"invalid BigQuery table: {table!r}")
    if not columns:
        raise ValueError("columns must not be empty")
    allowed_types = {"STRING", "INT64", "FLOAT64", "TIMESTAMP", "DATE",
                     "BOOL", "BYTES"}
    lines = [f"CREATE TABLE IF NOT EXISTS `{dataset}.{table}` ("]
    col_lines = []
    for name, bq_type in columns:
        if not _IDENTIFIER.match(name):
            raise ValueError(f"invalid column name: {name!r}")
        if bq_type not in allowed_types:
            raise ValueError(f"unsupported BigQuery type: {bq_type!r}")
        col_lines.append(f"  {name} {bq_type}")
    lines.append(",\n".join(col_lines))
    lines.append(")")
    if partition_column:
        if partition_column not in {c for c, _ in columns}:
            raise ValueError(
                f"partition column {partition_column!r} not in columns")
        lines.append(f"PARTITION BY DATE({partition_column})")
    lines.append("OPTIONS (description = 'Gold table mirrored from the "
                 "media session streaming pipeline');")
    return "\n".join(lines)


def write_measurement(summary: dict, out_dir: Path | str) -> dict:
    """Write the measurement summary JSON + dashboard CSV; return paths."""
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    summary_path = out / "measurement_summary.json"
    summary_path.write_text(json.dumps(summary, indent=2, default=str))
    rows = measurement_rows(summary)
    csv_path = out / "measurement_dashboard.csv"
    rows.to_csv(csv_path, index=False)
    return {"summary_json": str(summary_path), "dashboard_csv": str(csv_path),
            "dates": len(summary), "metrics": int(len(rows))}
