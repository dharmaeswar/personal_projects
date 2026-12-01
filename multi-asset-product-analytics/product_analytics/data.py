"""Seeded synthetic data for the multi-asset product analytics demo.

All strategies, peer funds, flows and returns are invented and seeded.
Nothing here describes a real fund, real AUM, real flows, or any real
asset manager's products.
"""

from __future__ import annotations

STRATEGIES = [
    # name, asset_class, aum_usd_m, net_flow_usd_m (12m), ret_1y, ret_3y,
    # ret_5y, bench_1y, bench_3y, bench_5y, expense_ratio_pct, volatility_pct
    ("Balanced Growth 60/40", "Multi-Asset", 4820.0, 312.0, 9.8, 7.4, 8.1, 9.1, 6.9, 7.6, 0.62, 11.2),
    ("Target-Date Retirement 2045", "Multi-Asset", 9150.0, 640.0, 10.6, 8.0, 8.8, 10.2, 7.7, 8.4, 0.45, 12.6),
    ("Target-Date Retirement 2035", "Multi-Asset", 7310.0, 388.0, 9.4, 7.1, 7.9, 9.0, 6.8, 7.5, 0.47, 11.0),
    ("Global Multi-Asset Income", "Multi-Asset", 2640.0, -96.0, 6.2, 5.0, 5.6, 6.0, 4.8, 5.3, 0.58, 8.4),
    ("US Large Cap Core Equity", "Equity", 12840.0, 915.0, 14.2, 11.3, 12.0, 13.5, 10.8, 11.4, 0.35, 15.1),
    ("International Developed Equity", "Equity", 5930.0, 204.0, 11.7, 8.9, 9.2, 11.1, 8.5, 8.8, 0.52, 14.3),
    ("US Core Fixed Income", "Fixed Income", 8470.0, -210.0, 4.1, 3.2, 3.8, 3.9, 3.0, 3.5, 0.30, 5.2),
    ("High Yield Corporate Bond", "Fixed Income", 1980.0, 88.0, 7.9, 6.1, 6.4, 7.4, 5.8, 6.0, 0.55, 8.9),
    ("Short Duration Bond", "Fixed Income", 3120.0, 145.0, 3.4, 2.9, 3.1, 3.2, 2.7, 2.9, 0.28, 2.8),
    ("Real Assets Diversified", "Multi-Asset", 1470.0, 62.0, 8.3, 6.6, 7.0, 7.9, 6.2, 6.6, 0.71, 10.5),
    ("Small Cap Value Equity", "Equity", 2210.0, -58.0, 12.4, 9.6, 10.1, 11.8, 9.2, 9.7, 0.68, 18.2),
    ("Emerging Markets Equity", "Equity", 1760.0, 41.0, 13.1, 9.0, 9.4, 12.6, 8.7, 9.0, 0.79, 19.4),
]

# Peer universes (Morningstar/eVestment-style peer groups) used for
# competitive positioning: peer 3-year annualised returns, percent.
PEER_RETURNS_3Y = {
    "Multi-Asset": [4.1, 5.2, 5.8, 6.3, 6.9, 7.2, 7.7, 8.1, 8.6, 9.0],
    "Equity": [7.4, 8.2, 8.8, 9.5, 10.1, 10.8, 11.4, 12.0, 12.6, 13.2],
    "Fixed Income": [2.1, 2.5, 2.9, 3.3, 3.7, 4.0, 4.4, 4.8, 5.2, 5.6],
}

FIELDS = (
    "name", "asset_class", "aum_usd_m", "net_flow_usd_m",
    "ret_1y", "ret_3y", "ret_5y", "bench_1y", "bench_3y", "bench_5y",
    "expense_ratio_pct", "volatility_pct",
)


def load_strategies():
    """Return the seeded strategy rows as a list of dicts."""
    return [dict(zip(FIELDS, row)) for row in STRATEGIES]


def load_peer_returns():
    """Return the seeded peer-universe 3-year returns by asset class."""
    return {k: list(v) for k, v in PEER_RETURNS_3Y.items()}
