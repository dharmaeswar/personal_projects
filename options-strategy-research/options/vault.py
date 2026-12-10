"""Vault allocation, rebalancing and monitoring engine (synthetic data).

Models the strategy lifecycle a vault curator runs -- research inputs
(pool yield, utilization, liquidity, risk score), allocation under caps,
backtesting over seeded daily pool states, rebalancing only when drift
or risk breaches a threshold, and monitoring alerts on live positions.

All pools, yields and prices are synthetic and seeded. This is an
off-chain research/backtest model: it makes no onchain calls, holds no
keys, and claims no DeFi protocol experience.
"""
from __future__ import annotations

import math
import random
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Pool:
    name: str
    apy: float          # annual yield, e.g. 0.08 = 8%
    utilization: float  # 0..1, share of supplied liquidity borrowed
    liquidity_usd: float
    risk_score: float   # 0 (safest) .. 1 (riskiest), due-diligence input


@dataclass(frozen=True)
class VaultConfig:
    max_weight_per_pool: float = 0.40
    min_liquidity_usd: float = 1_000_000.0
    max_utilization: float = 0.92
    max_risk_score: float = 0.70
    rebalance_band: float = 0.05   # absolute weight drift that triggers a trade
    min_trade_fraction: float = 0.01
    cash_buffer: float = 0.05      # fraction kept unallocated for withdrawals


def eligible(pool: Pool, cfg: VaultConfig) -> bool:
    return (pool.liquidity_usd >= cfg.min_liquidity_usd
            and pool.utilization <= cfg.max_utilization
            and pool.risk_score <= cfg.max_risk_score
            and pool.apy > 0)


def target_weights(pools: list[Pool], cfg: VaultConfig) -> dict[str, float]:
    """Risk-adjusted yield weights with a per-pool cap (water-filling)."""
    live = [p for p in pools if eligible(p, cfg)]
    if not live:
        return {}
    investable = 1.0 - cfg.cash_buffer
    scores = {p.name: p.apy / (0.25 + p.risk_score) for p in live}
    weights: dict[str, float] = {}
    remaining, pool_set = investable, dict(scores)
    while pool_set:
        total = sum(pool_set.values())
        capped = [n for n, s in pool_set.items()
                  if remaining * s / total > cfg.max_weight_per_pool]
        if not capped:
            for n, s in pool_set.items():
                weights[n] = remaining * s / total
            break
        for n in capped:
            weights[n] = cfg.max_weight_per_pool
            remaining -= cfg.max_weight_per_pool
            del pool_set[n]
        if remaining <= 1e-12:
            break
    return weights


def rebalance_trades(current: dict[str, float], target: dict[str, float],
                     cfg: VaultConfig) -> dict[str, float]:
    """Trades (target-current) only where drift breaches the band."""
    trades = {}
    for name in set(current) | set(target):
        delta = target.get(name, 0.0) - current.get(name, 0.0)
        if abs(delta) >= cfg.rebalance_band and abs(delta) >= cfg.min_trade_fraction:
            trades[name] = delta
    return trades


def monitor(pools: list[Pool], weights: dict[str, float],
            cfg: VaultConfig) -> list[str]:
    alerts = []
    by_name = {p.name: p for p in pools}
    for name, w in weights.items():
        p = by_name.get(name)
        if p is None:
            alerts.append(f"{name}: held but missing from pool feed")
            continue
        if w > cfg.max_weight_per_pool + 1e-9:
            alerts.append(f"{name}: weight {w:.1%} over cap {cfg.max_weight_per_pool:.0%}")
        if p.utilization > cfg.max_utilization:
            alerts.append(f"{name}: utilization {p.utilization:.1%} over limit")
        if p.liquidity_usd < cfg.min_liquidity_usd:
            alerts.append(f"{name}: liquidity ${p.liquidity_usd:,.0f} below floor")
        if p.risk_score > cfg.max_risk_score:
            alerts.append(f"{name}: risk score {p.risk_score:.2f} over limit")
    return alerts


def seeded_pool_history(days: int = 180, seed: int = 7) -> list[list[Pool]]:
    rng = random.Random(seed)
    base = [("lending-a", 0.065, 0.72, 48e6, 0.30),
            ("lending-b", 0.082, 0.80, 31e6, 0.45),
            ("lending-c", 0.110, 0.86, 12e6, 0.62),
            ("yield-d", 0.052, 0.61, 64e6, 0.22),
            ("yield-e", 0.095, 0.78, 9e6, 0.55),
            ("rwa-f", 0.047, 0.55, 80e6, 0.18)]
    history = []
    apys = [b[1] for b in base]
    for _ in range(days):
        day = []
        for i, (name, _, util, liq, risk) in enumerate(base):
            apys[i] = max(0.005, apys[i] * math.exp(rng.gauss(0, 0.03)))
            day.append(Pool(name, apys[i],
                            min(0.98, max(0.2, util + rng.gauss(0, 0.02))),
                            liq * (1 + rng.gauss(0, 0.01)), risk))
        history.append(day)
    return history


@dataclass
class BacktestResult:
    final_value: float
    total_return: float
    annualized_return: float
    max_drawdown: float
    rebalances: int
    alerts: int
    daily_values: list[float] = field(default_factory=list)


def backtest(history: list[list[Pool]], cfg: VaultConfig | None = None,
             start_value: float = 1_000_000.0,
             cost_bps: float = 5.0) -> BacktestResult:
    """Daily accrual at held pools' APY; rebalance on band breach only.

    Weights for day t are set from day t-1 pool states (no look-ahead).
    """
    cfg = cfg or VaultConfig()
    value, peak, max_dd = start_value, start_value, 0.0
    weights: dict[str, float] = {}
    rebalances = alerts = 0
    values = [value]
    for t, pools in enumerate(history):
        if t > 0:
            by_name = {p.name: p for p in pools}
            daily = sum(w * by_name[n].apy / 365.0
                        for n, w in weights.items() if n in by_name)
            value *= (1.0 + daily)
            # weights drift with relative accrual
            grown = {n: w * (1.0 + by_name[n].apy / 365.0)
                     for n, w in weights.items() if n in by_name}
            tot = sum(grown.values()) + cfg.cash_buffer
            weights = {n: g / tot for n, g in grown.items()}
        target = target_weights(pools, cfg)
        trades = rebalance_trades(weights, target, cfg) if weights else {}
        if not weights and target:
            weights, rebalances = dict(target), rebalances + 1
        elif trades:
            turnover = sum(abs(d) for d in trades.values()) / 2.0
            value *= (1.0 - turnover * cost_bps / 10_000.0)
            for n, d in trades.items():
                weights[n] = max(0.0, weights.get(n, 0.0) + d)
            weights = {n: w for n, w in weights.items() if w > 1e-9}
            rebalances += 1
        alerts += len(monitor(pools, weights, cfg))
        peak = max(peak, value)
        max_dd = max(max_dd, 1.0 - value / peak)
        values.append(value)
    days = max(1, len(history))
    total = value / start_value - 1.0
    return BacktestResult(value, total, (1 + total) ** (365.0 / days) - 1.0,
                          max_dd, rebalances, alerts, values)
