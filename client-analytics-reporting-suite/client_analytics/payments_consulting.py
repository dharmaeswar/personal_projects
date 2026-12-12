"""Payments consulting analytics: client segmentation and storyline.

Added Dec 12, 2026 for a Visa Consulting and Analytics Analyst role
(REF091334W): detailed analysis on client data to identify trends and
themes, market/segment research, disaggregating a volume problem into
accounts x frequency x ticket drivers, and turning the findings into a
client-ready storyline and presentation outline. All data is synthetic
and seeded; no real client, issuer or Visa data is used.
"""

import math
import random

SEGMENTS = ("consumer_credit", "debit", "small_business")
MONTHS = tuple(f"2026-{m:02d}" for m in range(1, 7))


def synthetic_client_months(seed=12):
    """Seeded monthly issuer-client data: 3 segments x 6 months.

    Volume is built as active_accounts x transactions_per_account x
    average_ticket so the driver decomposition is exact by construction.
    """
    rng = random.Random(seed)
    base = {
        "consumer_credit": (82000, 14.5, 68.0, 0.012),
        "debit": (145000, 22.0, 41.0, 0.006),
        "small_business": (19000, 31.0, 112.0, 0.018),
    }
    rows = []
    for segment in SEGMENTS:
        accounts, freq, ticket, growth = base[segment]
        for i, month in enumerate(MONTHS):
            a = accounts * (1 + growth) ** i * rng.uniform(0.995, 1.005)
            f = freq * (1 + 0.004 * i) * rng.uniform(0.99, 1.01)
            t = ticket * (1 + 0.002 * i) * rng.uniform(0.99, 1.01)
            rows.append({
                "segment": segment,
                "month": month,
                "active_accounts": round(a),
                "transactions": round(a * f),
                "volume": round(a * f * t, 2),
                "digital_share": round(min(0.92, 0.48 + 0.03 * i
                                           + rng.uniform(-0.01, 0.01)), 4),
            })
    return rows


def validate_rows(rows):
    """Completeness/consistency checks; bad rows are queued as exceptions,
    never dropped silently. Returns (valid, exceptions)."""
    valid, exceptions, seen = [], [], set()
    for row in rows:
        problems = []
        key = (row.get("segment"), row.get("month"))
        if key in seen:
            problems.append("duplicate segment-month")
        seen.add(key)
        for field in ("active_accounts", "transactions", "volume"):
            value = row.get(field)
            if value is None:
                problems.append(f"missing {field}")
            elif value <= 0:
                problems.append(f"non-positive {field}")
        share = row.get("digital_share")
        if share is None or not 0 <= share <= 1:
            problems.append("digital_share outside 0-1")
        if not problems and row["transactions"] < row["active_accounts"]:
            problems.append("fewer transactions than active accounts")
        if problems:
            exceptions.append({"segment": row.get("segment"),
                               "month": row.get("month"),
                               "problems": problems})
        else:
            valid.append(row)
    return valid, exceptions


def _aggregate(rows):
    accounts = sum(r["active_accounts"] for r in rows) / len(rows)
    transactions = sum(r["transactions"] for r in rows) / len(rows)
    volume = sum(r["volume"] for r in rows) / len(rows)
    return {
        "active_accounts": accounts,
        "transactions_per_account": transactions / accounts,
        "average_ticket": volume / transactions,
        "volume": volume,
        "spend_per_account": volume / accounts,
    }


def segment_summary(rows):
    """Per-segment share, growth and unit economics from valid rows.

    Growth compares the second half of the months with the first half.
    """
    months = sorted({r["month"] for r in rows})
    half = len(months) // 2
    first, second = set(months[:half]), set(months[half:])
    total_volume = sum(r["volume"] for r in rows)
    summary = {}
    for segment in sorted({r["segment"] for r in rows}):
        seg = [r for r in rows if r["segment"] == segment]
        agg = _aggregate(seg)
        vol_first = sum(r["volume"] for r in seg if r["month"] in first)
        vol_second = sum(r["volume"] for r in seg if r["month"] in second)
        summary[segment] = {
            **agg,
            "volume_share": sum(r["volume"] for r in seg) / total_volume,
            "growth_pct": (vol_second / vol_first - 1) * 100,
            "digital_share": sum(r["digital_share"] for r in seg) / len(seg),
        }
    return summary


def decompose_volume_change(rows, segment):
    """Disaggregate one segment's volume change, first half vs second
    half, into accounts, frequency and ticket drivers. Log contributions
    sum exactly to the total log volume change."""
    months = sorted({r["month"] for r in rows})
    half = len(months) // 2
    seg = [r for r in rows if r["segment"] == segment]
    before = _aggregate([r for r in seg if r["month"] in months[:half]])
    after = _aggregate([r for r in seg if r["month"] in months[half:]])
    drivers = {}
    for name in ("active_accounts", "transactions_per_account",
                 "average_ticket"):
        drivers[name] = math.log(after[name] / before[name])
    total = math.log(after["volume"] / before["volume"])
    return {"segment": segment, "drivers": drivers, "total_log_change": total,
            "volume_change_pct": (after["volume"] / before["volume"] - 1) * 100,
            "residual": total - sum(drivers.values())}


def storyline(summary):
    """Ranked plain-language takeaways, largest theme first."""
    by_share = sorted(summary.items(), key=lambda kv: -kv[1]["volume_share"])
    by_growth = sorted(summary.items(), key=lambda kv: -kv[1]["growth_pct"])
    top, fastest = by_share[0], by_growth[0]
    lines = [
        f"{top[0]} drives {top[1]['volume_share']:.1%} of volume; "
        f"protecting its engagement matters most.",
        f"{fastest[0]} grows fastest at {fastest[1]['growth_pct']:.1f}% "
        f"(second half vs first half).",
    ]
    for segment, stats in by_share:
        lines.append(
            f"{segment}: ${stats['spend_per_account']:,.0f} spend per account, "
            f"{stats['transactions_per_account']:.1f} transactions per account, "
            f"${stats['average_ticket']:.0f} average ticket, "
            f"{stats['digital_share']:.0%} digital share.")
    return lines


def presentation_outline(summary):
    """Client-ready slide outline adapted from a standard template:
    each slide carries one key message and its supporting metric."""
    lines = storyline(summary)
    slides = [
        {"slide": "Executive summary", "key_message": lines[0],
         "support": "segment volume share"},
        {"slide": "Growth themes", "key_message": lines[1],
         "support": "second-half vs first-half volume growth by segment"},
        {"slide": "Segment deep dive",
         "key_message": "Unit economics differ sharply by segment.",
         "support": "; ".join(lines[2:])},
        {"slide": "Recommendations",
         "key_message": "Prioritise engagement in the largest segment and "
                        "test pricing/product actions in the fastest-growing.",
         "support": "driver decomposition: accounts, frequency, ticket"},
    ]
    return slides
