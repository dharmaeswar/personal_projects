"""Systematic equity screening: value score + fundamental exclusion overlay.

Synthetic seeded data only. Screens securities on operating-earnings
purity, balance-sheet strength and business-risk flags, ranks survivors
by a value/quality composite, builds capped portfolio weights, and
reports sector attribution and rebalance trades.
"""
from dataclasses import dataclass


@dataclass(frozen=True)
class Security:
    ticker: str
    sector: str
    price: float
    earnings_yield: float      # operating earnings / price
    earnings_purity: float     # 0..1 share of earnings from operations
    leverage: float            # debt / equity
    interest_coverage: float
    business_risk: float       # 0..1, higher is riskier


def exclusion_reasons(s: Security) -> list[str]:
    reasons = []
    if s.earnings_purity < 0.6:
        reasons.append("low operating-earnings purity")
    if s.leverage > 2.5:
        reasons.append("weak balance sheet: high leverage")
    if s.interest_coverage < 2.0:
        reasons.append("weak balance sheet: low interest coverage")
    if s.business_risk > 0.75:
        reasons.append("high business risk")
    if s.earnings_yield <= 0:
        reasons.append("non-positive operating earnings yield")
    return reasons


def composite_score(s: Security) -> float:
    return (100 * s.earnings_yield + 2.0 * s.earnings_purity
            - 0.5 * s.leverage + 0.1 * min(s.interest_coverage, 10)
            - 2.0 * s.business_risk)


def screen(securities):
    kept, excluded = [], {}
    for s in securities:
        r = exclusion_reasons(s)
        if r:
            excluded[s.ticker] = r
        else:
            kept.append(s)
    kept.sort(key=composite_score, reverse=True)
    return kept, excluded


def capped_weights(ranked, cap=0.25):
    """Score-proportional weights with a per-name cap (water-filling)."""
    if not ranked:
        return {}
    raw = {s.ticker: max(composite_score(s), 0.01) for s in ranked}
    weights, remaining, pool = {}, 1.0, dict(raw)
    while pool:
        total = sum(pool.values())
        over = [t for t, v in pool.items() if remaining * v / total > cap]
        if not over:
            for t, v in pool.items():
                weights[t] = remaining * v / total
            break
        for t in over:
            weights[t] = cap
            remaining -= cap
            del pool[t]
        if remaining <= 1e-12:
            break
    return weights


def sector_attribution(securities, weights, returns, benchmark_sector_weights):
    """Allocation + selection attribution by sector (Brinson-style, simplified)."""
    by_ticker = {s.ticker: s for s in securities}
    port_sector, port_ret = {}, {}
    for t, w in weights.items():
        sec = by_ticker[t].sector
        port_sector[sec] = port_sector.get(sec, 0.0) + w
        port_ret[sec] = port_ret.get(sec, 0.0) + w * returns.get(t, 0.0)
    bench_ret = sum(benchmark_sector_weights.get(sec, 0) *
                    (port_ret[sec] / port_sector[sec] if port_sector.get(sec) else 0)
                    for sec in port_sector)
    out = {}
    for sec, w in port_sector.items():
        sec_ret = port_ret[sec] / w if w else 0.0
        bw = benchmark_sector_weights.get(sec, 0.0)
        out[sec] = {"weight": w, "return": sec_ret,
                    "allocation": (w - bw) * (sec_ret - bench_ret),
                    "contribution": w * sec_ret}
    return out


def rebalance_trades(current_shares, target_weights, prices, portfolio_value):
    trades = {}
    for t, w in target_weights.items():
        target_shares = w * portfolio_value / prices[t]
        delta = target_shares - current_shares.get(t, 0.0)
        if abs(delta) > 1e-9:
            trades[t] = delta
    for t, sh in current_shares.items():
        if t not in target_weights and sh:
            trades[t] = -sh
    return trades


def seeded_universe():
    rows = [
        ("AAA", "Industrials", 50, .09, .92, .8, 6.0, .30),
        ("BBB", "Financials", 80, .11, .85, 1.9, 3.5, .45),
        ("CCC", "Health Care", 120, .06, .95, .4, 9.0, .25),
        ("DDD", "Energy", 40, .13, .55, 1.2, 4.0, .60),      # purity fail
        ("EEE", "Consumer", 65, .08, .88, 3.1, 2.8, .50),    # leverage fail
        ("FFF", "Technology", 200, .05, .90, .3, 12.0, .35),
        ("GGG", "Industrials", 35, .10, .80, 1.0, 5.0, .82), # risk fail
        ("HHH", "Financials", 55, .12, .78, 2.2, 2.6, .55),
    ]
    return [Security(*r) for r in rows]
