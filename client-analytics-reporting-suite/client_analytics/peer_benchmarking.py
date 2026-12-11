"""Peer benchmarking for financial-institution portfolio metrics.

Added Dec 11, 2026 for a Visa Consulting & Analytics Benchmarking Analyst
role: compare one institution against a peer group on revenue, profitability,
growth, engagement, credit and operating metrics; quantify the gap to the
peer median and top quartile; decompose a profitability gap into drivers;
and emit executive-ready summary rows. All data is synthetic and seeded;
no real institution, client or Visa data is used.
"""

import random
import statistics

METRICS = (
    "revenue_per_account", "portfolio_profitability_pct", "growth_pct",
    "engagement_rate", "credit_loss_pct", "operating_expense_ratio",
)
# Metrics where a lower value is better performance.
LOWER_IS_BETTER = {"credit_loss_pct", "operating_expense_ratio"}


def synthetic_peers(n=24, seed=11):
    """Seeded peer institutions with the six benchmark metrics."""
    rng = random.Random(seed)
    peers = []
    for i in range(n):
        peers.append({
            "institution": f"Peer-{i + 1:02d}",
            "segment": rng.choice(["consumer_credit", "debit", "credit_union",
                                   "small_business", "commercial_card"]),
            "revenue_per_account": round(rng.uniform(180, 520), 2),
            "portfolio_profitability_pct": round(rng.uniform(0.8, 4.6), 3),
            "growth_pct": round(rng.uniform(-2.0, 14.0), 3),
            "engagement_rate": round(rng.uniform(0.32, 0.81), 4),
            "credit_loss_pct": round(rng.uniform(1.2, 6.8), 3),
            "operating_expense_ratio": round(rng.uniform(0.38, 0.74), 4),
        })
    return peers


def validate_peers(peers):
    """Completeness/consistency checks; bad rows are reported, never dropped
    silently. Returns (valid, exceptions)."""
    valid, exceptions, seen = [], [], set()
    for row in peers:
        problems = []
        if row.get("institution") in seen:
            problems.append("duplicate institution")
        seen.add(row.get("institution"))
        for metric in METRICS:
            value = row.get(metric)
            if value is None:
                problems.append(f"missing {metric}")
            elif metric in ("engagement_rate", "operating_expense_ratio") \
                    and not 0 <= value <= 1:
                problems.append(f"{metric} outside 0-1")
            elif metric != "growth_pct" and value < 0:
                problems.append(f"negative {metric}")
        if problems:
            exceptions.append({"institution": row.get("institution"),
                               "problems": problems})
        else:
            valid.append(row)
    return valid, exceptions


def _percentile_rank(value, values, lower_is_better):
    """Share of peers the value beats, as a 0-100 percentile."""
    if lower_is_better:
        beaten = sum(1 for v in values if v > value)
    else:
        beaten = sum(1 for v in values if v < value)
    return round(100.0 * beaten / len(values), 1) if values else None


def benchmark_client(client, peers):
    """Per-metric peer median, top-quartile threshold, client percentile,
    and signed gap to median / top quartile (positive gap = opportunity)."""
    rows = []
    for metric in METRICS:
        values = sorted(p[metric] for p in peers)
        lower = metric in LOWER_IS_BETTER
        median = statistics.median(values)
        # Top quartile = 75th percentile of performance.
        cut = values[len(values) // 4] if lower else values[3 * len(values) // 4]
        value = client[metric]
        sign = -1 if lower else 1
        rows.append({
            "metric": metric,
            "client": value,
            "peer_median": round(median, 4),
            "top_quartile": cut,
            "percentile": _percentile_rank(value, values, lower),
            "gap_to_median": round(sign * (median - value), 4),
            "gap_to_top_quartile": round(sign * (cut - value), 4),
        })
    return rows


def driver_decomposition(client, peer_median_row):
    """Split a profitability gap (pp) into revenue, credit-loss and opex
    drivers that sum exactly to the total gap."""
    revenue = round((peer_median_row["revenue_per_account"]
                     - client["revenue_per_account"]) / 100.0, 4)
    credit = round(client["credit_loss_pct"]
                   - peer_median_row["credit_loss_pct"], 4)
    opex = round(100.0 * (client["operating_expense_ratio"]
                          - peer_median_row["operating_expense_ratio"]), 4)
    total = round(peer_median_row["portfolio_profitability_pct"]
                  - client["portfolio_profitability_pct"], 4)
    residual = round(total - revenue - credit - opex, 4)
    return {"revenue_driver_pp": revenue, "credit_driver_pp": credit,
            "opex_driver_pp": opex, "residual_pp": residual,
            "total_gap_pp": total}


def executive_summary(rows):
    """Plain-language findings: largest opportunities first."""
    ranked = sorted(rows, key=lambda r: r["percentile"])
    lines = []
    for r in ranked:
        if r["percentile"] < 50:
            lines.append(
                f"{r['metric']}: {r['percentile']}th percentile vs peers; "
                f"gap to median {r['gap_to_median']}, to top quartile "
                f"{r['gap_to_top_quartile']} — opportunity area.")
        else:
            lines.append(
                f"{r['metric']}: {r['percentile']}th percentile vs peers — "
                f"at or above peer median.")
    return lines
