"""Exotic equity derivatives Monte Carlo pricing, Greeks and FRTB-SA-style
sensitivity aggregation (illustrative, not a regulatory implementation).

Added for exotic-desk quantitative engineering work: path-dependent payoffs
(arithmetic Asian, knock-out barrier, autocallable note) priced by seeded
antithetic GBM Monte Carlo, bump-and-revalue Greeks under common random
numbers, and a simplified sensitivities-based aggregation in the spirit of
FRTB SA (weighted sensitivities, intra-/inter-bucket correlation).

Benchmarks: an Asian option with a single fixing and a barrier option with
an unreachable barrier both collapse to the vanilla Black-Scholes price, so
the Monte Carlo engine can be checked against a closed form.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from .pricing import black_scholes_call, black_scholes_put


@dataclass(frozen=True)
class Market:
    spot: float = 100.0
    rate: float = 0.03
    dividend: float = 0.01
    volatility: float = 0.25
    maturity: float = 1.0


def simulate_paths(market: Market, steps: int, n_paths: int, seed: int = 42):
    """Antithetic risk-neutral GBM paths, shape (n_paths, steps + 1)."""
    if steps < 1 or n_paths < 2:
        raise ValueError("steps >= 1 and n_paths >= 2 required")
    rng = np.random.default_rng(seed)
    half = n_paths // 2
    z_half = rng.standard_normal((half, steps))
    z = np.vstack([z_half, -z_half])
    if z.shape[0] < n_paths:  # odd count: one extra plain draw
        z = np.vstack([z, rng.standard_normal((1, steps))])
    dt = market.maturity / steps
    drift = (market.rate - market.dividend - 0.5 * market.volatility ** 2) * dt
    diffusion = market.volatility * np.sqrt(dt) * z
    log_paths = np.cumsum(drift + diffusion, axis=1)
    paths = market.spot * np.exp(log_paths)
    return np.hstack([np.full((n_paths, 1), market.spot), paths])


def _discounted_mean(payoff: np.ndarray, market: Market) -> tuple[float, float]:
    discounted = np.exp(-market.rate * market.maturity) * payoff
    price = float(discounted.mean())
    stderr = float(discounted.std(ddof=1) / np.sqrt(len(discounted)))
    return price, stderr


def asian_price(market, strike, kind="call", fixings=12, n_paths=40000, seed=42):
    """Arithmetic-average Asian option; fixings=1 is the vanilla option."""
    paths = simulate_paths(market, fixings, n_paths, seed)
    average = paths[:, 1:].mean(axis=1)
    payoff = np.maximum(average - strike, 0.0) if kind == "call" \
        else np.maximum(strike - average, 0.0)
    return _discounted_mean(payoff, market)


def barrier_price(market, strike, barrier, kind="call", direction="up-and-out",
                  steps=50, n_paths=40000, seed=42):
    """Knock-out barrier option monitored on the simulation grid."""
    paths = simulate_paths(market, steps, n_paths, seed)
    if direction == "up-and-out":
        alive = paths.max(axis=1) < barrier
    elif direction == "down-and-out":
        alive = paths.min(axis=1) > barrier
    else:
        raise ValueError(f"unknown direction {direction!r}")
    terminal = paths[:, -1]
    intrinsic = np.maximum(terminal - strike, 0.0) if kind == "call" \
        else np.maximum(strike - terminal, 0.0)
    return _discounted_mean(np.where(alive, intrinsic, 0.0), market)


def autocallable_price(market, coupon=0.08, autocall_level=1.0,
                       barrier_level=0.6, observations=4, n_paths=40000,
                       seed=42):
    """Autocallable note, notional 1: redeems early at 1 + accrued coupon
    when spot >= autocall_level * spot0 on an observation date; otherwise
    pays 1 + total coupon if final spot >= barrier, else spot ratio."""
    paths = simulate_paths(market, observations, n_paths, seed)
    ratio = paths[:, 1:] / market.spot
    payoff = np.empty(n_paths)
    redeemed = np.zeros(n_paths, dtype=bool)
    dt = market.maturity / observations
    for i in range(observations - 1):
        hit = (~redeemed) & (ratio[:, i] >= autocall_level)
        payoff[hit] = np.exp(market.rate * (market.maturity - (i + 1) * dt)) \
            * (1.0 + coupon * (i + 1) * dt)
        # payoff above is future-valued to maturity so one discount applies
        redeemed |= hit
    final = ratio[:, -1]
    rest = ~redeemed
    payoff[rest] = np.where(final[rest] >= barrier_level,
                            1.0 + coupon * market.maturity, final[rest])
    return _discounted_mean(payoff, market)


def bump_greeks(pricer, market: Market, spot_bump=0.01, vol_bump=0.01):
    """Delta/gamma/vega by bump-and-revalue; pricer(market) -> (price, se).
    The pricer must reuse its seed so bumps share common random numbers."""
    base, _ = pricer(market)
    up = Market(**{**market.__dict__, "spot": market.spot * (1 + spot_bump)})
    down = Market(**{**market.__dict__, "spot": market.spot * (1 - spot_bump)})
    p_up, _ = pricer(up)
    p_down, _ = pricer(down)
    h = market.spot * spot_bump
    delta = (p_up - p_down) / (2 * h)
    gamma = (p_up - 2 * base + p_down) / h ** 2
    vol_up = Market(**{**market.__dict__,
                       "volatility": market.volatility + vol_bump})
    p_vol, _ = pricer(vol_up)
    vega = (p_vol - base) / vol_bump
    return {"price": base, "delta": delta, "gamma": gamma, "vega": vega}


def frtb_sa_aggregate(weighted_sensitivities, rho_intra=0.5, rho_inter=0.3):
    """Simplified FRTB-SA-style aggregation: buckets of weighted
    sensitivities combined with intra-bucket correlation, then buckets
    combined with inter-bucket correlation. Illustrative only."""
    bucket_capital = []
    for bucket in weighted_sensitivities:
        ws = np.asarray(bucket, dtype=float)
        if ws.size == 0:
            bucket_capital.append(0.0)
            continue
        var = (1 - rho_intra) * float((ws ** 2).sum()) \
            + rho_intra * float(ws.sum()) ** 2
        bucket_capital.append(np.sqrt(max(var, 0.0)))
    kb = np.asarray(bucket_capital)
    if kb.size == 0:
        return 0.0
    total_var = (1 - rho_inter) * float((kb ** 2).sum()) \
        + rho_inter * float(kb.sum()) ** 2
    return float(np.sqrt(max(total_var, 0.0)))


def vanilla_benchmarks(market: Market, strike: float):
    """Closed-form vanilla prices the exotic engine must collapse to."""
    tau = market.maturity
    # Black-Scholes helpers assume no dividend; adjust spot for yield.
    adj_spot = market.spot * np.exp(-market.dividend * tau)
    return {
        "call": black_scholes_call(adj_spot, strike, tau, market.rate,
                                   market.volatility),
        "put": black_scholes_put(adj_spot, strike, tau, market.rate,
                                 market.volatility),
    }
