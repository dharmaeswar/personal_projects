"""Fixed-income bond pricing and risk analytics.

A bond is a semiannual-coupon instrument priced off a ZeroCurve plus an
optional credit spread.  Duration and convexity are effective measures
computed by bumping the yield and repricing, so they stay consistent
with the pricing function by construction.
"""

from __future__ import annotations

from .curves import ZeroCurve


class Bond:
    """One fixed-income holding.  All amounts are per the face value."""

    def __init__(self, bond_id, sector, face, coupon, maturity_years,
                 spread_bp=0.0):
        if face <= 0:
            raise ValueError("face must be positive")
        if maturity_years <= 0:
            raise ValueError("maturity_years must be positive")
        self.bond_id = bond_id
        self.sector = sector
        self.face = float(face)
        self.coupon = float(coupon)  # annual coupon rate, e.g. 0.045
        self.maturity_years = float(maturity_years)
        self.spread_bp = float(spread_bp)

    def cashflows(self):
        """List of (time_years, cashflow) per 100 par, semiannual."""
        n = int(round(self.maturity_years * 2))
        coupon_payment = self.coupon / 2.0 * 100.0
        flows = [(k / 2.0, coupon_payment) for k in range(1, n + 1)]
        t_last, cf_last = flows[-1]
        flows[-1] = (t_last, cf_last + 100.0)
        return flows

    def price(self, curve, spread_bp=None, maturity_years=None):
        """Clean price per 100 par off the curve plus spread."""
        spread = self.spread_bp if spread_bp is None else spread_bp
        mat = self.maturity_years if maturity_years is None \
            else maturity_years
        n = int(round(mat * 2))
        coupon_payment = self.coupon / 2.0 * 100.0
        pv = 0.0
        for k in range(1, n + 1):
            t = k / 2.0
            cf = coupon_payment + (100.0 if k == n else 0.0)
            pv += cf * curve.discount_factor(t, spread_bp=spread)
        return pv

    def market_value(self, curve):
        """Market value of the full holding."""
        return self.price(curve) / 100.0 * self.face

    def ytm(self, price):
        """Yield to maturity (annual, semiannual compounding) by bisection."""
        n = int(round(self.maturity_years * 2))
        coupon_payment = self.coupon / 2.0 * 100.0

        def price_at(y):
            pv = 0.0
            for k in range(1, n + 1):
                cf = coupon_payment + (100.0 if k == n else 0.0)
                pv += cf / (1.0 + y / 2.0) ** k
            return pv

        lo, hi = -0.09, 1.0
        for _ in range(200):
            mid = (lo + hi) / 2.0
            if price_at(mid) > price:
                lo = mid
            else:
                hi = mid
        return (lo + hi) / 2.0

    def effective_duration(self, curve, bump_bp=10.0):
        """Effective (option-free) duration in years, via repricing."""
        p0 = self.price(curve)
        p_up = self.price(curve.shifted(bps=bump_bp))
        p_dn = self.price(curve.shifted(bps=-bump_bp))
        dy = 2.0 * bump_bp / 10000.0
        return (p_dn - p_up) / (dy * p0)

    def effective_convexity(self, curve, bump_bp=10.0):
        """Effective convexity via repricing."""
        p0 = self.price(curve)
        p_up = self.price(curve.shifted(bps=bump_bp))
        p_dn = self.price(curve.shifted(bps=-bump_bp))
        dy = bump_bp / 10000.0
        return (p_up + p_dn - 2.0 * p0) / (dy * dy * p0)

    def dv01(self, curve):
        """Dollar value of a 1bp parallel move, for the full holding."""
        duration = self.effective_duration(curve)
        return duration * self.market_value(curve) * 0.0001

    def key_rate_durations(self, curve, buckets=((0, 2), (2, 5), (5, 10),
                                                  (10, 30)), bump_bp=10.0):
        """Key-rate durations per tenor bucket; they sum to ~ duration."""
        p0 = self.price(curve)
        out = {}
        for lo, hi in buckets:
            bumped = curve.bumped_bucket(lo, hi, bump_bp)
            p_up = self.price(bumped)
            bumped_dn = curve.bumped_bucket(lo, hi, -bump_bp)
            p_dn = self.price(bumped_dn)
            dy = 2.0 * bump_bp / 10000.0
            out[f"{lo:g}-{hi:g}y"] = (p_dn - p_up) / (dy * p0)
        return out
