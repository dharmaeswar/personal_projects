"""Indicative NAV and premium/discount for a fixed-income ETF basket.

The basket is a list of bonds, each with a par amount, a clean price
(per 100 par) and a staleness flag (True when the bond has not traded
recently, so its price is a stale mark).  The iNAV per share is the
basket market value divided by shares outstanding.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class BasketBond:
    name: str
    par: float          # par amount held in the creation unit
    price: float        # clean price per 100 par
    stale: bool = False  # True when the last trade is old (stale mark)


def basket_value(bonds):
    """Total market value of the creation-unit basket."""
    if not bonds:
        raise ValueError("basket must not be empty")
    return sum(b.par * b.price / 100.0 for b in bonds)


def inav_per_share(bonds, shares_outstanding):
    """Indicative NAV per ETF share."""
    if shares_outstanding <= 0:
        raise ValueError("shares_outstanding must be positive")
    return basket_value(bonds) / shares_outstanding


def premium_discount_bps(market_price, nav_per_share):
    """Premium (+) or discount (-) of the market price vs iNAV, in bps."""
    if nav_per_share <= 0:
        raise ValueError("nav_per_share must be positive")
    return (market_price - nav_per_share) / nav_per_share * 10_000.0


def stale_share(bonds):
    """Fraction of basket value carried on stale marks (0..1)."""
    total = basket_value(bonds)
    stale = sum(b.par * b.price / 100.0 for b in bonds if b.stale)
    return stale / total


def premium_summary(bonds, shares_outstanding, market_price):
    """One dict with iNAV, premium/discount and stale share."""
    nav = inav_per_share(bonds, shares_outstanding)
    return {
        "basket_value": round(basket_value(bonds), 2),
        "inav_per_share": round(nav, 4),
        "market_price": market_price,
        "premium_bps": round(premium_discount_bps(market_price, nav), 2),
        "stale_share_pct": round(stale_share(bonds) * 100.0, 2),
    }
