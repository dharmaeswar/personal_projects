"""Positioning and technicals for rates: z-scores, momentum, RSI-style gauge.

Inputs are seeded synthetic yield histories (daily 10y yields in percent);
nothing here is real market data.
"""

import math


def mean(values):
    return sum(values) / len(values)


def stdev(values):
    m = mean(values)
    return math.sqrt(sum((v - m) ** 2 for v in values) / len(values))


def zscore(current, history):
    """Standardised distance of the current level from its history."""
    sd = stdev(history)
    if sd == 0:
        return 0.0
    return (current - mean(history)) / sd


def momentum(history, days=5):
    """Change over the last `days` observations (percentage points)."""
    if len(history) < days + 1:
        raise ValueError("history too short for momentum window")
    return history[-1] - history[-1 - days]


def rsi_like(changes, period=14):
    """RSI-style 0-100 oscillator on a series of daily changes.

    Uses Wilder smoothing on gains vs losses; a flat series returns 50.
    """
    if len(changes) < period:
        raise ValueError("need at least `period` changes")
    gains = [max(c, 0.0) for c in changes[-period:]]
    losses = [max(-c, 0.0) for c in changes[-period:]]
    avg_gain = sum(gains) / period
    avg_loss = sum(losses) / period
    if avg_gain == 0 and avg_loss == 0:
        return 50.0
    if avg_loss == 0:
        return 100.0
    rs = avg_gain / avg_loss
    return round(100.0 - 100.0 / (1.0 + rs), 1)


def technicals(current_yield_pct, history_pct):
    """Full technical snapshot for one tenor's yield history (percent)."""
    changes = [b - a for a, b in zip(history_pct, history_pct[1:])]
    z = zscore(current_yield_pct, history_pct)
    mom = momentum(history_pct)
    rsi = rsi_like(changes)
    if z >= 1.0:
        level = "rich in yield (high vs history) — bonds cheap"
    elif z <= -1.0:
        level = "low in yield (low vs history) — bonds rich"
    else:
        level = "within its recent range"
    if rsi >= 70:
        gauge = "overbought in yield terms (yields stretched high)"
    elif rsi <= 30:
        gauge = "oversold in yield terms (yields stretched low)"
    else:
        gauge = "neutral momentum"
    return {
        "zscore": round(z, 2),
        "momentum_5d_pp": round(mom, 2),
        "rsi_14d": rsi,
        "level_read": level,
        "momentum_read": gauge,
    }
