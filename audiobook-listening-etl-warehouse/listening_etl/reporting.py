"""BI aggregates for the audiobook listening warehouse.

These are the reporting queries a BI tool (e.g. Amazon QuickSight) would
consume: daily listening minutes per title, completion rate by genre, and
top titles by listening time. Exported as CSV datasets.
"""

from __future__ import annotations

import csv
import sqlite3
from pathlib import Path


def daily_title_minutes(conn: sqlite3.Connection) -> list[dict]:
    """Listening minutes per title per day (active rows only)."""
    rows = conn.execute(
        """SELECT f.date_key, t.title, t.genre,
                  ROUND(SUM(f.listened_seconds) / 60.0, 1) AS minutes,
                  COUNT(*) AS sessions
           FROM fact_listening_session f
           JOIN dim_title t ON f.title_key = t.title_key
           WHERE f.archived = 0
           GROUP BY f.date_key, t.title, t.genre
           ORDER BY f.date_key, minutes DESC"""
    ).fetchall()
    return [
        {"date": r[0], "title": r[1], "genre": r[2], "minutes": r[3], "sessions": r[4]}
        for r in rows
    ]


def completion_rate_by_genre(conn: sqlite3.Connection) -> list[dict]:
    """Share of sessions finished, by genre."""
    rows = conn.execute(
        """SELECT t.genre, COUNT(*) AS sessions,
                  SUM(f.completed) AS finished,
                  ROUND(100.0 * SUM(f.completed) / COUNT(*), 1) AS completion_pct
           FROM fact_listening_session f
           JOIN dim_title t ON f.title_key = t.title_key
           WHERE f.archived = 0
           GROUP BY t.genre ORDER BY completion_pct DESC"""
    ).fetchall()
    return [
        {
            "genre": r[0],
            "sessions": r[1],
            "finished": r[2],
            "completion_pct": r[3],
        }
        for r in rows
    ]


def top_titles(conn: sqlite3.Connection, limit: int = 5) -> list[dict]:
    """Top titles by total listening minutes."""
    rows = conn.execute(
        """SELECT t.title, t.author,
                  ROUND(SUM(f.listened_seconds) / 60.0, 1) AS minutes,
                  COUNT(DISTINCT f.member_key) AS listeners
           FROM fact_listening_session f
           JOIN dim_title t ON f.title_key = t.title_key
           WHERE f.archived = 0
           GROUP BY t.title, t.author
           ORDER BY minutes DESC LIMIT ?""",
        (limit,),
    ).fetchall()
    return [
        {"title": r[0], "author": r[1], "minutes": r[2], "listeners": r[3]}
        for r in rows
    ]


def export_bi_csv(conn: sqlite3.Connection, out_dir: str | Path) -> list[Path]:
    """Write the three BI datasets as CSV files for QuickSight ingestion."""
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    datasets = {
        "daily_title_minutes.csv": daily_title_minutes(conn),
        "completion_rate_by_genre.csv": completion_rate_by_genre(conn),
        "top_titles.csv": top_titles(conn),
    }
    written: list[Path] = []
    for name, rows in datasets.items():
        path = out / name
        with open(path, "w", newline="", encoding="utf-8") as handle:
            if not rows:
                continue
            writer = csv.DictWriter(handle, fieldnames=list(rows[0].keys()))
            writer.writeheader()
            writer.writerows(rows)
        written.append(path)
    return written
