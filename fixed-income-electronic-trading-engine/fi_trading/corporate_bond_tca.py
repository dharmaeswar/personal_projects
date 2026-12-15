"""Corporate-bond transaction-cost analysis on synthetic seeded trades.

Models the research side of a credit QR/trader desk: implementation
shortfall vs arrival mid, TCA grouped by venue / channel / rating,
a simple liquidity score, and venue ranking. All data synthetic;
no live trading, voice, or counterparty workflow is claimed.
"""
from dataclasses import dataclass
from statistics import mean, median

@dataclass(frozen=True)
class BondTrade:
    bond: str; rating: str; side: str  # BUY / SELL
    qty_mm: float; exec_price: float; arrival_mid: float
    venue: str; channel: str  # VOICE / ELECTRONIC
    issue_size_bn: float; age_years: float; quoted_spread_bps: float

def shortfall_bps(t: BondTrade) -> float:
    """Signed cost vs arrival mid; positive = worse for the trader."""
    if t.arrival_mid <= 0: raise ValueError("arrival_mid must be positive")
    raw = (t.exec_price - t.arrival_mid) / t.arrival_mid * 10000
    return raw if t.side == "BUY" else -raw

def liquidity_score(t: BondTrade) -> float:
    """0-100: larger/newer issues and tighter spreads score higher."""
    size = min(t.issue_size_bn / 2.0, 1.0) * 40
    age = max(0.0, 1 - t.age_years / 10.0) * 30
    spread = max(0.0, 1 - t.quoted_spread_bps / 100.0) * 30
    return round(size + age + spread, 2)

def _group(trades, key):
    out = {}
    for t in trades: out.setdefault(key(t), []).append(t)
    return {k: {"trades": len(v), "qty_mm": round(sum(x.qty_mm for x in v), 2),
                "mean_shortfall_bps": round(mean(shortfall_bps(x) for x in v), 3),
                "median_shortfall_bps": round(median(shortfall_bps(x) for x in v), 3),
                "mean_liquidity": round(mean(liquidity_score(x) for x in v), 2)}
            for k, v in sorted(out.items())}

def tca_summary(trades):
    if not trades: raise ValueError("no trades")
    return {"trades": len(trades),
            "mean_shortfall_bps": round(mean(shortfall_bps(t) for t in trades), 3),
            "by_venue": _group(trades, lambda t: t.venue),
            "by_channel": _group(trades, lambda t: t.channel),
            "by_rating": _group(trades, lambda t: t.rating)}

def venue_ranking(trades):
    """Venues ranked cheapest-first by mean shortfall (min 1 trade)."""
    return sorted(tca_summary(trades)["by_venue"].items(),
                  key=lambda kv: kv[1]["mean_shortfall_bps"])

def seeded_trades():
    rows = [
        ("IG-TECH-30Y","A","BUY",5,98.10,98.05,"VENUE-A","ELECTRONIC",1.8,2,18),
        ("IG-TECH-30Y","A","BUY",3,98.14,98.06,"VENUE-B","VOICE",1.8,2,18),
        ("IG-FIN-10Y","BBB","SELL",8,99.20,99.28,"VENUE-A","ELECTRONIC",1.2,4,25),
        ("HY-EN-5Y","BB","BUY",2,95.60,95.40,"VENUE-B","VOICE",0.6,6,65),
        ("HY-EN-5Y","BB","SELL",1,95.10,95.35,"VENUE-A","ELECTRONIC",0.6,6,65),
        ("IG-HLTH-7Y","AA","BUY",10,100.05,100.02,"VENUE-A","ELECTRONIC",2.0,1,10),
    ]
    return [BondTrade(*r) for r in rows]
