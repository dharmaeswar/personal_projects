"""Seeded synthetic benchmark universe and price history.

Forty-one synthetic stocks across six sectors, with benchmark weights that sum
to 1.0 and a seeded geometric-Brownian-motion price path per name (252
trading days).  Tickers AAA-HHH are invented; prices and returns are
synthetic.
"""

import math
import random

SECTORS = ["Technology", "Health Care", "Financials", "Energy",
           "Consumer", "Industrials"]

# (ticker, sector, benchmark weight, annual drift, annual volatility)
CONSTITUENTS = [
    ("AAA", "Technology", 0.055, 0.10, 0.28), ("AAB", "Technology", 0.048, 0.09, 0.30),
    ("AAC", "Technology", 0.042, 0.11, 0.32), ("AAD", "Technology", 0.036, 0.08, 0.26),
    ("AAE", "Technology", 0.030, 0.07, 0.24), ("AAF", "Technology", 0.024, 0.12, 0.34),
    ("AAG", "Technology", 0.020, 0.06, 0.22), ("BAA", "Health Care", 0.045, 0.08, 0.22),
    ("BAB", "Health Care", 0.038, 0.07, 0.20), ("BAC", "Health Care", 0.032, 0.09, 0.24),
    ("BAD", "Health Care", 0.026, 0.06, 0.19), ("BAE", "Health Care", 0.020, 0.05, 0.18),
    ("CAA", "Financials", 0.042, 0.07, 0.20), ("CAB", "Financials", 0.036, 0.06, 0.18),
    ("CAC", "Financials", 0.030, 0.08, 0.22), ("CAD", "Financials", 0.024, 0.05, 0.17),
    ("CAE", "Financials", 0.018, 0.06, 0.19), ("DAA", "Energy", 0.032, 0.05, 0.30),
    ("DAB", "Energy", 0.026, 0.04, 0.28), ("DAC", "Energy", 0.020, 0.06, 0.32),
    ("DAD", "Energy", 0.014, 0.03, 0.26), ("EAA", "Consumer", 0.038, 0.07, 0.20),
    ("EAB", "Consumer", 0.032, 0.06, 0.19), ("EAC", "Consumer", 0.026, 0.08, 0.22),
    ("EAD", "Consumer", 0.020, 0.05, 0.17), ("EAE", "Consumer", 0.016, 0.06, 0.18),
    ("FAA", "Industrials", 0.034, 0.06, 0.21), ("FAB", "Industrials", 0.028, 0.07, 0.23),
    ("FAC", "Industrials", 0.022, 0.05, 0.19), ("FAD", "Industrials", 0.018, 0.06, 0.20),
    ("FAE", "Industrials", 0.014, 0.04, 0.17), ("GAA", "Technology", 0.018, 0.09, 0.27),
    ("GAB", "Health Care", 0.016, 0.07, 0.21), ("GAC", "Financials", 0.015, 0.06, 0.18),
    ("GAD", "Energy", 0.012, 0.05, 0.29), ("GAE", "Consumer", 0.013, 0.06, 0.19),
    ("GAF", "Industrials", 0.012, 0.05, 0.20), ("GAG", "Technology", 0.011, 0.08, 0.25),
    ("GAH", "Health Care", 0.010, 0.06, 0.20), ("GAI", "Financials", 0.009, 0.05, 0.17),
    ("GAJ", "Consumer", 0.008, 0.06, 0.19),
]

DAYS = 252


def benchmark_weights():
    """Ticker -> benchmark weight; sums to 1.0 by construction."""
    total = sum(w for _, _, w, _, _ in CONSTITUENTS)
    return {t: w / total for t, _, w, _, _ in CONSTITUENTS}


def sector_of(ticker):
    for t, s, _, _, _ in CONSTITUENTS:
        if t == ticker:
            return s
    raise KeyError(ticker)


def generate_prices(seed=42, days=DAYS):
    """Seeded daily close prices: {ticker: [price_0 .. price_days]}.

    Geometric Brownian motion with per-name drift/vol.  Starting prices
    are seeded between $40 and $180.  Deterministic for a given seed.
    """
    rng = random.Random(seed)
    prices = {}
    for ticker, _, _, drift, vol in CONSTITUENTS:
        start = rng.uniform(40.0, 180.0)
        path = [round(start, 4)]
        dt = 1.0 / 252.0
        for _ in range(days):
            shock = rng.gauss(0.0, 1.0)
            step = math.exp((drift - 0.5 * vol * vol) * dt
                            + vol * math.sqrt(dt) * shock)
            path.append(round(path[-1] * step, 4))
        prices[ticker] = path
    return prices


def benchmark_returns(prices):
    """Daily benchmark total return from cap-weighted constituent prices."""
    weights = benchmark_weights()
    rets = []
    for day in range(1, DAYS + 1):
        r = 0.0
        for ticker, path in prices.items():
            r += weights[ticker] * (path[day] / path[day - 1] - 1.0)
        rets.append(r)
    return rets


def daily_returns(prices, ticker):
    path = prices[ticker]
    return [path[d] / path[d - 1] - 1.0 for d in range(1, len(path))]


def correlation(xs, ys):
    """Pearson correlation of two equal-length return series."""
    n = len(xs)
    mx = sum(xs) / n
    my = sum(ys) / n
    num = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    den = math.sqrt(sum((x - mx) ** 2 for x in xs)
                    * sum((y - my) ** 2 for y in ys))
    return num / den if den else 0.0
