"""Yield-curve construction and scenario shifts.

Zero rates are annual rates with semiannual compounding.  A curve is built
by bootstrapping zero rates from semiannual par yields, and discount factors
follow ``df(t) = 1 / (1 + r/2) ** (2t)``.  All data in this project is
synthetic and seeded; nothing here is a real market curve.
"""

from __future__ import annotations


class ZeroCurve:
    """Zero-coupon curve on a tenor grid (years) with linear interpolation."""

    def __init__(self, tenors, zero_rates):
        if len(tenors) != len(zero_rates):
            raise ValueError("tenors and zero_rates must have the same length")
        if any(t <= 0 for t in tenors):
            raise ValueError("tenors must be positive")
        if list(tenors) != sorted(tenors):
            raise ValueError("tenors must be ascending")
        self.tenors = list(tenors)
        self.zero_rates = list(zero_rates)

    def zero_rate(self, t):
        """Zero rate at time t (years), linearly interpolated, flat outside."""
        if t <= self.tenors[0]:
            return self.zero_rates[0]
        if t >= self.tenors[-1]:
            return self.zero_rates[-1]
        for i in range(len(self.tenors) - 1):
            t0, t1 = self.tenors[i], self.tenors[i + 1]
            if t0 <= t <= t1:
                r0, r1 = self.zero_rates[i], self.zero_rates[i + 1]
                return r0 + (r1 - r0) * (t - t0) / (t1 - t0)
        return self.zero_rates[-1]

    def discount_factor(self, t, spread_bp=0.0):
        """Discount factor at t, with an optional spread in basis points."""
        r = self.zero_rate(t) + spread_bp / 10000.0
        return 1.0 / (1.0 + r / 2.0) ** (2.0 * t)

    def shifted(self, bps=0.0, shape="parallel"):
        """Return a new curve with a rate shift applied.

        Shapes: ``parallel`` (same shift everywhere), ``steepener``
        (short end down, long end up, pivoting at 5y), ``flattener``
        (the reverse), ``twist`` (short end up, long end down, pivoting
        at 10y).  ``bps`` is the size of the move at the far end.
        """
        new_rates = []
        for t, r in zip(self.tenors, self.zero_rates):
            if shape == "parallel":
                shift = bps
            elif shape == "steepener":
                shift = bps * (t - 5.0) / 25.0
            elif shape == "flattener":
                shift = -bps * (t - 5.0) / 25.0
            elif shape == "twist":
                shift = bps * (10.0 - t) / 10.0
            else:
                raise ValueError(f"unknown shift shape: {shape}")
            new_rates.append(r + shift / 10000.0)
        return ZeroCurve(self.tenors, new_rates)

    def bumped_bucket(self, lo, hi, bps):
        """Return a curve with only the tenor bucket (lo, hi] bumped.

        Half-open buckets keep neighbouring key-rate durations from
        double-counting the shared grid tenor.
        """
        new_rates = []
        for t, r in zip(self.tenors, self.zero_rates):
            if lo < t <= hi:
                new_rates.append(r + bps / 10000.0)
            else:
                new_rates.append(r)
        return ZeroCurve(self.tenors, new_rates)


def bootstrap_curve(tenors, par_yields):
    """Bootstrap zero rates from semiannual par yields.

    Each par bond pays a semiannual coupon of ``par_yield / 2`` per 100
    par and redeems at 100.  The zero rate at each tenor is solved by
    bisection so the bond reprices at par.
    """
    if len(tenors) != len(par_yields):
        raise ValueError("tenors and par_yields must have the same length")
    zero_rates = []
    for tenor, par_yield in zip(tenors, par_yields):
        n = int(round(tenor * 2))
        coupon = par_yield / 2.0 * 100.0

        # Earlier tenors are already solved, so coupon dates before the
        # final one must be discounted at the bootstrapped curve, not at
        # the trial rate.  Recompute with the partial curve for accuracy.
        def price_with_partial_curve(r):
            pv = 0.0
            partial = ZeroCurve(tenors[: len(zero_rates)], zero_rates) \
                if zero_rates else None
            for k in range(1, n):
                t = k / 2.0
                if partial is not None and t <= partial.tenors[-1]:
                    df = partial.discount_factor(t)
                elif partial is not None:
                    # Coupon date between the last solved tenor and this
                    # one: interpolate the zero rate up to the trial rate,
                    # matching the curve's linear interpolation.
                    t_prev = partial.tenors[-1]
                    r_prev = partial.zero_rates[-1]
                    r_interp = r_prev + (r - r_prev) * \
                        (t - t_prev) / (tenor - t_prev)
                    df = 1.0 / (1.0 + r_interp / 2.0) ** (2.0 * t)
                else:
                    df = 1.0 / (1.0 + r / 2.0) ** (2.0 * t)
                pv += coupon * df
            pv += (100.0 + coupon) / (1.0 + r / 2.0) ** (2.0 * tenor)
            return pv

        lo, hi = -0.04, 0.50
        for _ in range(200):
            mid = (lo + hi) / 2.0
            if price_with_partial_curve(mid) > 100.0:
                lo = mid
            else:
                hi = mid
        zero_rates.append((lo + hi) / 2.0)
    return ZeroCurve(tenors, zero_rates)
