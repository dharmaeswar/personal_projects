"""Data extraction / validation checks for the strategy dataset.

The JD asks for experience with data extraction, validation, analysis
and reporting: these checks run before any KPI is published, and every
failure is queued for review instead of being silently dropped.
"""

from __future__ import annotations

REQUIRED_FIELDS = (
    "name", "asset_class", "aum_usd_m", "net_flow_usd_m",
    "ret_1y", "ret_3y", "ret_5y", "bench_1y", "bench_3y", "bench_5y",
    "expense_ratio_pct", "volatility_pct",
)

KNOWN_CLASSES = {"Equity", "Fixed Income", "Multi-Asset"}


def validate_strategies(rows):
    """Return a list of issue dicts; empty list means the data is clean.

    Each issue has severity (error/warning), the strategy name, and a
    plain-language message.
    """
    issues = []
    seen_names = set()
    for row in rows:
        name = row.get("name") or "<unnamed>"
        for field in REQUIRED_FIELDS:
            if field not in row or row[field] is None:
                issues.append({"severity": "error", "strategy": name,
                               "message": f"missing value for {field}"})
        if name in seen_names:
            issues.append({"severity": "error", "strategy": name,
                           "message": "duplicate strategy name"})
        seen_names.add(name)
        if row.get("asset_class") not in KNOWN_CLASSES:
            issues.append({"severity": "error", "strategy": name,
                           "message": f"unknown asset class "
                                      f"{row.get('asset_class')!r}"})
        aum = row.get("aum_usd_m")
        if isinstance(aum, (int, float)) and aum <= 0:
            issues.append({"severity": "error", "strategy": name,
                           "message": "AUM must be positive"})
        vol = row.get("volatility_pct")
        if isinstance(vol, (int, float)) and vol < 0:
            issues.append({"severity": "error", "strategy": name,
                           "message": "volatility cannot be negative"})
        fee = row.get("expense_ratio_pct")
        if isinstance(fee, (int, float)) and not 0 <= fee <= 2.0:
            issues.append({"severity": "warning", "strategy": name,
                           "message": f"expense ratio {fee}% outside "
                                      f"the expected 0-2% range"})
        for horizon in ("ret_1y", "ret_3y", "ret_5y"):
            ret = row.get(horizon)
            if isinstance(ret, (int, float)) and not -50 <= ret <= 100:
                issues.append({"severity": "warning", "strategy": name,
                               "message": f"{horizon} of {ret}% looks "
                                          f"out of range (-50 to 100)"})
    return issues


def clean_rows(rows):
    """Return (valid_rows, issues): drop error rows, keep warning rows."""
    issues = validate_strategies(rows)
    error_names = {i["strategy"] for i in issues if i["severity"] == "error"}
    valid = [r for r in rows if (r.get("name") or "<unnamed>") not in error_names]
    return valid, issues
