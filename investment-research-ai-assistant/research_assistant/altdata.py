"""Alternative-data dataset validation for a long/short research process.

Added Dec 17, 2026 for Cadian Capital — Investment Data Analyst (Handshake
12212430): source, clean and validate structured/unstructured datasets
(app-download style proxies), flag anomalies, and emit a dashboard summary
plus an agentic research workflow plan. All data is synthetic and seeded.
"""
from __future__ import annotations

import statistics
from dataclasses import dataclass


@dataclass(frozen=True)
class AltDataPoint:
    ticker: str
    week: int
    app_downloads: float | None
    web_traffic: float | None
    source: str = "synthetic"


def seeded_panel() -> list[AltDataPoint]:
    """Deterministic 3-ticker x 12-week panel with planted issues."""
    rows: list[AltDataPoint] = []
    bases = {"AAA": (1000.0, 5000.0), "BBB": (800.0, 3200.0), "CCC": (1200.0, 6100.0)}
    for ticker, (app, web) in bases.items():
        for week in range(1, 13):
            a = app * (1 + 0.01 * week)
            w = web * (1 + 0.005 * week)
            if ticker == "AAA" and week >= 10:
                a *= 1.35  # planted level shift up
            if ticker == "BBB" and week == 7:
                a = None  # planted missing value
            if ticker == "CCC" and week == 5:
                w *= 4.0  # planted spike / likely scrape error
            rows.append(AltDataPoint(ticker, week, a, w))
    rows.append(rows[0])  # planted duplicate
    return rows


def clean_panel(rows: list[AltDataPoint]) -> tuple[list[AltDataPoint], dict]:
    seen: set[tuple] = set()
    cleaned, dupes, missing = [], 0, 0
    for r in rows:
        key = (r.ticker, r.week)
        if key in seen:
            dupes += 1
            continue
        seen.add(key)
        if r.app_downloads is None or r.web_traffic is None:
            missing += 1
        cleaned.append(r)
    cleaned.sort(key=lambda r: (r.ticker, r.week))
    return cleaned, {"input_rows": len(rows), "duplicates_removed": dupes,
                     "rows_with_missing": missing, "output_rows": len(cleaned)}


def anomaly_flags(rows: list[AltDataPoint], z_thresh: float = 2.5) -> list[dict]:
    """Week-over-week % change z-score flags per ticker/metric."""
    flags = []
    by_ticker: dict[str, list[AltDataPoint]] = {}
    for r in rows:
        by_ticker.setdefault(r.ticker, []).append(r)
    for ticker, series in by_ticker.items():
        for metric in ("app_downloads", "web_traffic"):
            changes = []
            for prev, cur in zip(series, series[1:]):
                p, c = getattr(prev, metric), getattr(cur, metric)
                if p and c is not None:
                    changes.append((cur.week, (c - p) / p))
            if len(changes) < 4:
                continue
            vals = [v for _, v in changes]
            mu, sd = statistics.mean(vals), statistics.pstdev(vals)
            if sd == 0:
                continue
            for week, v in changes:
                z = (v - mu) / sd
                if abs(z) >= z_thresh:
                    flags.append({"ticker": ticker, "week": week, "metric": metric,
                                  "pct_change": round(v, 4), "z": round(z, 2)})
    return sorted(flags, key=lambda f: (f["ticker"], f["week"]))


def dashboard(rows: list[AltDataPoint]) -> list[dict]:
    cleaned, _ = clean_panel(rows)
    out = []
    for ticker in sorted({r.ticker for r in cleaned}):
        s = [r for r in cleaned if r.ticker == ticker and r.app_downloads is not None]
        first, last = s[0].app_downloads, s[-1].app_downloads
        out.append({"ticker": ticker, "weeks": len(s),
                    "app_momentum_pct": round(100 * (last - first) / first, 2),
                    "latest_app_downloads": round(last, 1)})
    return out


def agentic_workflow(flags: list[dict]) -> list[dict]:
    """Deterministic research-agent steps: triage each flag, never auto-trade."""
    steps = []
    for f in flags:
        action = ("verify scrape/source before use" if abs(f["pct_change"]) > 1
                  else "deep-dive company/industry data and brief PM")
        steps.append({**f, "next_step": action, "auto_trade": False})
    return steps


def altdata_report(rows: list[AltDataPoint] | None = None) -> dict:
    rows = seeded_panel() if rows is None else rows
    cleaned, quality = clean_panel(rows)
    flags = anomaly_flags(cleaned)
    return {"quality": quality, "anomalies": flags,
            "dashboard": dashboard(rows), "workflow": agentic_workflow(flags)}
