"""US Treasury cash-futures basis pricing.

A Treasury futures contract delivers the cheapest-to-deliver (CTD) bond
from a deliverable basket.  The gross basis is the cash price minus the
futures price scaled by the bond's conversion factor; the net basis
subtracts carry (coupon earned minus repo funding over the holding
period).  A negative net basis means the cash bond is cheap versus the
future — the long-basis trade.  The implied repo rate is the funding
rate that makes the net basis zero; a bond trading special in repo has
a low implied repo, and losing specialness can switch the CTD.

Prices are per 100 par, yields and repo rates are decimals, basis is
reported in price points and in basis points of price (1 point = 100 bps).
All market data in this package is synthetic and seeded in code.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class DeliverableBond:
    name: str
    coupon: float            # annual coupon, decimal (0.0425 = 4.25%)
    maturity_years: float
    clean_price: float       # clean price per 100 par
    conversion_factor: float
    repo_rate: float         # repo funding rate, decimal


def gross_basis_points(bond, futures_price):
    """Cash price minus futures price times the conversion factor."""
    return round(bond.clean_price - futures_price * bond.conversion_factor, 4)


def gross_basis_bps(bond, futures_price):
    """Gross basis in basis points of price (1 point = 100 bps)."""
    return round(gross_basis_points(bond, futures_price) * 100.0, 2)


def carry_points(bond, days_to_delivery):
    """Coupon earned minus repo funding over the holding period, points.

    Coupon accrues on 100 par; funding is the repo rate on the cash
    price.  Both use actual/360 day count.
    """
    if days_to_delivery <= 0:
        raise ValueError("days_to_delivery must be positive")
    year_fraction = days_to_delivery / 360.0
    coupon_income = bond.coupon * 100.0 * year_fraction
    funding = bond.repo_rate * bond.clean_price * year_fraction
    return round(coupon_income - funding, 4)


def net_basis_points(bond, futures_price, days_to_delivery):
    """Gross basis minus carry, in price points."""
    return round(
        gross_basis_points(bond, futures_price)
        - carry_points(bond, days_to_delivery),
        4,
    )


def net_basis_bps(bond, futures_price, days_to_delivery):
    """Net basis in basis points of price."""
    return round(net_basis_points(bond, futures_price, days_to_delivery) * 100.0, 2)


def implied_repo_rate(bond, futures_price, days_to_delivery):
    """Repo rate that makes the net basis zero, as a decimal.

    Solves funding = coupon income - gross basis for the repo rate.
    """
    if days_to_delivery <= 0:
        raise ValueError("days_to_delivery must be positive")
    year_fraction = days_to_delivery / 360.0
    coupon_income = bond.coupon * 100.0 * year_fraction
    gross = gross_basis_points(bond, futures_price)
    return round(
        (coupon_income - gross) / (bond.clean_price * year_fraction), 6
    )


def basis_table(bonds, futures_price, days_to_delivery):
    """Per-bond gross basis, carry, net basis and implied repo."""
    return [
        {
            "name": b.name,
            "conversion_factor": b.conversion_factor,
            "gross_basis_bps": gross_basis_bps(b, futures_price),
            "carry_points": carry_points(b, days_to_delivery),
            "net_basis_bps": net_basis_bps(b, futures_price, days_to_delivery),
            "implied_repo_pct": round(
                implied_repo_rate(b, futures_price, days_to_delivery) * 100.0, 2
            ),
        }
        for b in bonds
    ]


def cheapest_to_deliver(bonds, futures_price, days_to_delivery):
    """The bond with the lowest net basis — the CTD."""
    if not bonds:
        raise ValueError("bonds must not be empty")
    return min(
        bonds,
        key=lambda b: net_basis_points(b, futures_price, days_to_delivery),
    ).name


def ctd_switch_analysis(bonds, futures_price, days_to_delivery, repo_shift):
    """Does the CTD change if its repo specialness disappears?

    repo_shift is added to the current CTD bond's repo rate only (e.g.
    the bond stops trading special).  Returns the CTD before and after,
    and whether it switched.
    """
    before = cheapest_to_deliver(bonds, futures_price, days_to_delivery)
    shifted = [
        DeliverableBond(
            b.name, b.coupon, b.maturity_years, b.clean_price,
            b.conversion_factor,
            b.repo_rate + repo_shift if b.name == before else b.repo_rate,
        )
        for b in bonds
    ]
    after = cheapest_to_deliver(shifted, futures_price, days_to_delivery)
    return {"ctd_before": before, "ctd_after": after, "switched": before != after}


def hedge_ratio_dv01(bond_dv01, futures_dv01):
    """Futures notional per $1 of bond notional for a DV01-neutral hedge."""
    if futures_dv01 <= 0:
        raise ValueError("futures_dv01 must be positive")
    return round(bond_dv01 / futures_dv01, 4)


def repo_specialness_bps(gc_repo_rate, special_repo_rate):
    """General-collateral repo minus the bond's special repo, in bps."""
    return round((gc_repo_rate - special_repo_rate) * 10000.0, 2)


def basis_signal(net_basis_bps_value, threshold_bps=10.0):
    """LONG_BASIS when cash is cheap vs futures, SHORT_BASIS when cash is
    rich, FLAT inside the threshold band."""
    if net_basis_bps_value < -threshold_bps:
        return "LONG_BASIS"
    if net_basis_bps_value > threshold_bps:
        return "SHORT_BASIS"
    return "FLAT"
