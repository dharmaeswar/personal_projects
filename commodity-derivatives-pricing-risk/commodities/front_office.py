"""Front-office commodities analytics: optimization, storage, nonlinear payoff.

Synthetic/caller-supplied inputs only; no real market data or trading claim.
Stdlib only so the library runs anywhere; interfaces mirror NumPy/SciPy style
(grid + golden-section search instead of scipy.optimize).
"""
import math


def golden_section_min(f, lo, hi, tol=1e-10, max_iter=200):
    """Minimize a unimodal scalar function; returns (x, f(x))."""
    if hi <= lo:
        raise ValueError("hi must exceed lo")
    inv_phi = (math.sqrt(5) - 1) / 2
    a, b = lo, hi
    c = b - inv_phi * (b - a)
    d = a + inv_phi * (b - a)
    for _ in range(max_iter):
        if b - a < tol:
            break
        if f(c) < f(d):
            b, d = d, c
            c = b - inv_phi * (b - a)
        else:
            a, c = c, d
            d = a + inv_phi * (b - a)
    x = (a + b) / 2
    return x, f(x)


def hedge_ratio_grid(deltas, prices, lot=1.0):
    """Integer lots minimizing residual delta; returns (lots, residual)."""
    if lot <= 0 or not prices:
        raise ValueError("lot>0 and prices required")
    exposure = sum(deltas)
    best = min(range(-200, 201), key=lambda n: abs(exposure + n * lot))
    return best, exposure + best * lot


def storage_intrinsic_value(forward_curve, capacity, injection_cost=0.0,
                            withdrawal_cost=0.0, max_rate=None):
    """Greedy intrinsic value of gas storage vs a forward curve.

    Buy cheapest months, sell dearest later months, respecting capacity
    and optional per-month rate. Returns dict with value and schedule.
    """
    if capacity <= 0 or len(forward_curve) < 2:
        raise ValueError("capacity>0 and >=2 curve points required")
    rate = max_rate if max_rate is not None else capacity
    inventory, cash, schedule = 0.0, 0.0, []
    # Pair each month as buy with best later sell; simple intrinsic heuristic.
    order = sorted(range(len(forward_curve)), key=lambda i: forward_curve[i])
    bought = {}
    for i in order:
        later = [j for j in range(i + 1, len(forward_curve))]
        if not later:
            continue
        j = max(later, key=lambda k: forward_curve[k])
        spread = forward_curve[j] - forward_curve[i] - injection_cost - withdrawal_cost
        if spread <= 0:
            continue
        room = min(rate, capacity - sum(bought.values()))
        if room <= 0:
            break
        bought[i] = room
        cash += spread * room
        schedule.append({"buy_month": i, "sell_month": j, "qty": room,
                         "spread": spread})
    return {"value": cash, "schedule": schedule, "capacity_used": sum(bought.values())}


def nonlinear_payoff(spot, legs):
    """Expiry payoff of option/future legs: dicts type/strike/qty/premium."""
    total = 0.0
    for leg in legs:
        q, k = leg.get("qty", 1.0), leg.get("strike", 0.0)
        kind = leg["type"]
        if kind == "call":
            payoff = max(spot - k, 0.0)
        elif kind == "put":
            payoff = max(k - spot, 0.0)
        elif kind == "future":
            payoff = spot - k
        elif kind == "straddle":
            payoff = abs(spot - k)
        else:
            raise ValueError(f"unknown leg type {kind}")
        total += q * (payoff - leg.get("premium", 0.0))
    return total


def breakevens(legs, lo=0.0, hi=500.0, steps=2000):
    """Spot levels where payoff crosses zero (bisection on sign changes)."""
    roots, prev_x, prev_y = [], lo, nonlinear_payoff(lo, legs)
    for s in range(1, steps + 1):
        x = lo + (hi - lo) * s / steps
        y = nonlinear_payoff(x, legs)
        if prev_y == 0:
            roots.append(prev_x)
        elif y * prev_y < 0:
            a, b = prev_x, x
            for _ in range(60):
                m = (a + b) / 2
                if nonlinear_payoff(a, legs) * nonlinear_payoff(m, legs) <= 0:
                    b = m
                else:
                    a = m
            roots.append((a + b) / 2)
        prev_x, prev_y = x, y
    return roots


def vol_bump_pnl(book_value_fn, base_vol, bump=0.01):
    """Vega estimate by bump-and-reprice of a caller-supplied pricer."""
    return (book_value_fn(base_vol + bump) - book_value_fn(base_vol - bump)) / (2 * bump)
