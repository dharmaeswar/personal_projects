"""Treasury supply and demand analysis: auctions, net issuance, pressure.

All auction and issuance figures are synthetic and seeded in code for
demonstration; they are not real Treasury auction results.
"""

# Seeded synthetic auction calendar: (tenor_years, size_usd_bn,
# bid_to_cover, tail_bp, maturing_usd_bn in the same window).
SEEDED_AUCTIONS = [
    (2.0, 69.0, 2.61, 0.3, 55.0),
    (3.0, 44.0, 2.55, 0.5, 38.0),
    (5.0, 70.0, 2.48, 0.4, 61.0),
    (7.0, 44.0, 2.52, 0.6, 40.0),
    (10.0, 39.0, 2.60, 0.2, 33.0),
    (20.0, 16.0, 2.38, 1.1, 13.0),
    (30.0, 24.0, 2.44, 0.8, 18.0),
]


def auction_stats(auctions):
    """Summarise an auction list: totals, weighted bid-to-cover, tails."""
    gross = sum(a[1] for a in auctions)
    maturing = sum(a[4] for a in auctions)
    w_cover = sum(a[1] * a[2] for a in auctions) / gross if gross else 0.0
    worst_tail = max(a[3] for a in auctions)
    return {
        "gross_issuance_bn": gross,
        "maturing_bn": maturing,
        "net_issuance_bn": gross - maturing,
        "weighted_bid_to_cover": round(w_cover, 2),
        "worst_tail_bp": worst_tail,
        "n_auctions": len(auctions),
    }


def supply_pressure_score(stats):
    """Score 0-100: higher = heavier net supply relative to demand.

    Combines net issuance (bigger is heavier), bid-to-cover (weaker
    demand is heavier) and worst tail (sloppy auctions are heavier).
    """
    net = stats["net_issuance_bn"]
    net_term = min(60.0, max(0.0, net) * 0.6)
    cover_term = max(0.0, (2.70 - stats["weighted_bid_to_cover"]) * 25.0)
    tail_term = min(15.0, stats["worst_tail_bp"] * 5.0)
    return round(min(100.0, net_term + cover_term + tail_term), 1)


def tenor_supply(auctions):
    """Per-tenor supply table: gross, maturing, net, bid-to-cover, tail."""
    rows = []
    for tenor, size, cover, tail, maturing in auctions:
        rows.append({
            "tenor_years": tenor,
            "gross_bn": size,
            "maturing_bn": maturing,
            "net_bn": round(size - maturing, 1),
            "bid_to_cover": cover,
            "tail_bp": tail,
            "demand": "strong" if cover >= 2.55 and tail <= 0.5 else (
                "soft" if cover < 2.45 or tail >= 1.0 else "average"),
        })
    return rows


def supply_verdict(stats, score):
    """Plain-words verdict on the supply backdrop for the strategy note."""
    if score >= 60:
        return ("Heavy net supply with softening auction demand: a headwind "
                "for duration, concentrated in the belly and long end.")
    if score >= 35:
        return ("Moderate net supply with average auction demand: supply is "
                "absorbed but leaves little cushion for a demand shock.")
    return ("Light net supply with solid auction demand: supply is a "
            "tailwind for duration at current levels.")
