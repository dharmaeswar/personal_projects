"""Fraud-pattern root-cause analysis.

Answers "what is driving fraud right now, and what changed?": fraud rate
and loss by pattern / channel / product, concentration, and emerging-pattern
detection (share shift vs a baseline window).
"""

from __future__ import annotations

from collections import Counter, defaultdict

from .data import Case


def fraud_rate(cases: list[Case]) -> float:
    if not cases:
        return 0.0
    return sum(1 for c in cases if c.outcome == "confirmed_fraud") / len(cases)


def total_fraud_loss(cases: list[Case]) -> float:
    return round(
        sum(c.amount_usd for c in cases if c.outcome == "confirmed_fraud"), 2
    )


def breakdown(cases: list[Case], key: str) -> list[dict]:
    """Per-value fraud rate, case count, share and loss for a Case field."""
    groups: dict[str, list[Case]] = defaultdict(list)
    for c in cases:
        groups[getattr(c, key)].append(c)
    total = len(cases) or 1
    rows = []
    for value, group in sorted(groups.items()):
        confirmed = [c for c in group if c.outcome == "confirmed_fraud"]
        rows.append(
            {
                "value": value,
                "cases": len(group),
                "share": round(len(group) / total, 4),
                "fraud_rate": round(len(confirmed) / len(group), 4) if group else 0.0,
                "confirmed": len(confirmed),
                "fraud_loss_usd": round(sum(c.amount_usd for c in confirmed), 2),
                "avg_amount_usd": round(
                    sum(c.amount_usd for c in group) / len(group), 2
                ),
            }
        )
    rows.sort(key=lambda r: r["fraud_loss_usd"], reverse=True)
    return rows


def top_patterns(cases: list[Case], n: int = 3) -> list[dict]:
    """Highest-loss fraud patterns, with their dominant channel."""
    rows = breakdown(cases, "pattern")[:n]
    for row in rows:
        subset = [c for c in cases if c.pattern == row["value"]]
        channel_counts = Counter(c.channel for c in subset)
        row["top_channel"] = channel_counts.most_common(1)[0][0]
        row["top_channel_share"] = round(
            channel_counts.most_common(1)[0][1] / len(subset), 4
        )
    return rows


def emerging_patterns(
    baseline: list[Case], recent: list[Case], min_share_shift: float = 0.03
) -> list[dict]:
    """Patterns whose case share moved vs baseline by at least the threshold.

    A positive shift flags a pattern growing in the mix (possible emerging
    attack); a negative shift flags one fading (possible control working).
    """
    def shares(cases: list[Case]) -> dict[str, float]:
        counts = Counter(c.pattern for c in cases)
        total = len(cases) or 1
        return {k: v / total for k, v in counts.items()}

    base, rec = shares(baseline), shares(recent)
    out = []
    for pattern in sorted(set(base) | set(rec)):
        shift = rec.get(pattern, 0.0) - base.get(pattern, 0.0)
        if abs(shift) >= min_share_shift:
            out.append(
                {
                    "pattern": pattern,
                    "baseline_share": round(base.get(pattern, 0.0), 4),
                    "recent_share": round(rec.get(pattern, 0.0), 4),
                    "share_shift": round(shift, 4),
                    "direction": "growing" if shift > 0 else "fading",
                }
            )
    out.sort(key=lambda r: abs(r["share_shift"]), reverse=True)
    return out


def root_cause_summary(cases: list[Case]) -> dict:
    """One-paragraph-ready summary of what drives fraud in this window."""
    by_pattern = breakdown(cases, "pattern")
    by_channel = breakdown(cases, "channel")
    top = by_pattern[0] if by_pattern else None
    return {
        "cases": len(cases),
        "fraud_rate": round(fraud_rate(cases), 4),
        "fraud_loss_usd": total_fraud_loss(cases),
        "top_pattern": top["value"] if top else None,
        "top_pattern_loss_usd": top["fraud_loss_usd"] if top else 0.0,
        "top_pattern_fraud_rate": top["fraud_rate"] if top else 0.0,
        "top_channel": by_channel[0]["value"] if by_channel else None,
        "pattern_rows": by_pattern,
        "channel_rows": by_channel,
    }
