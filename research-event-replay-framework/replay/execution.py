"""Agency execution analytics: simulate and measure an execution.

Built for agency trading research: take a parent order, slice it into
child orders (TWAP / VWAP style), fill each child against the replayed
bars, and measure what the execution cost — implementation shortfall
against the arrival price, slippage against the interval VWAP, and a
square-root-law market-impact estimate. Everything is deterministic and
runs on the same seeded synthetic bars as the replay and backtest
modules, so a run can be reproduced exactly.

All prices are per-share, quantities are in shares, and costs are
reported in basis points (1 bp = 0.01%). A positive shortfall or
slippage is always worse for the trader: a buy that pays above the
benchmark, or a sell that receives below it.
"""

from __future__ import annotations

import math

# Bars are the dicts produced by replay.to_bars: open/high/low/close,
# volume, trades, bar_start_ns.


def twap_schedule(total_qty: int, n_slices: int) -> list[int]:
    """Split a parent order into n near-equal child slices.

    The remainder goes to the earliest slices so the schedule is fully
    deterministic and always sums to total_qty.
    """
    if total_qty <= 0:
        raise ValueError("total_qty must be positive")
    if n_slices < 1:
        raise ValueError("n_slices must be >= 1")
    base, extra = divmod(total_qty, n_slices)
    return [base + 1 if i < extra else base for i in range(n_slices)]


def vwap_schedule(total_qty: int, bar_volumes: list[int]) -> list[int]:
    """Split a parent order in proportion to each bar's traded volume.

    Bars with no volume get no child order. The split is rounded to
    whole shares and the rounding remainder is put on the largest-volume
    bar, so the slices always sum to total_qty.
    """
    if total_qty <= 0:
        raise ValueError("total_qty must be positive")
    if not bar_volumes:
        raise ValueError("need at least one bar volume")
    if any(v < 0 for v in bar_volumes):
        raise ValueError("bar volumes must not be negative")
    total_vol = sum(bar_volumes)
    if total_vol <= 0:
        raise ValueError("total bar volume must be positive")
    raw = [total_qty * v / total_vol for v in bar_volumes]
    slices = [int(math.floor(r)) for r in raw]
    remainder = total_qty - sum(slices)
    if remainder:
        # Largest-volume bar absorbs the rounding remainder.
        biggest = max(range(len(bar_volumes)), key=lambda i: bar_volumes[i])
        slices[biggest] += remainder
    return slices


def _signed_cost_bps(side: str, fill_price: float, benchmark: float) -> float:
    """Cost in bps of filling at fill_price against a benchmark price.

    Positive means worse for the trader on either side.
    """
    if benchmark <= 0 or fill_price <= 0:
        raise ValueError("prices must be positive")
    if side == "buy":
        return (fill_price / benchmark - 1.0) * 10_000
    if side == "sell":
        return (benchmark / fill_price - 1.0) * 10_000
    raise ValueError("side must be 'buy' or 'sell'")


def simulate_execution(
    bars: list[dict],
    total_qty: int,
    side: str,
    slices: list[int] | None = None,
    participation_cap: float = 0.25,
) -> dict:
    """Fill a parent order against replayed bars and measure the cost.

    Each child slice fills at its bar's close (the bar's last traded
    price, a conservative fill proxy: no intra-bar price improvement is
    assumed). A child is capped at participation_cap of its bar's
    volume; any unfilled remainder rolls to the next bar, and whatever
    is still unfilled after the last bar is reported, not hidden.

    Returns the fills plus implementation shortfall (vs the arrival
    price, the first bar's open), VWAP slippage (vs the volume-weighted
    average price of the bars actually traded in), and fill rate.
    """
    if side not in ("buy", "sell"):
        raise ValueError("side must be 'buy' or 'sell'")
    if total_qty <= 0:
        raise ValueError("total_qty must be positive")
    if not bars:
        raise ValueError("need at least one bar")
    if not 0 < participation_cap <= 1.0:
        raise ValueError("participation_cap must be in (0, 1]")
    if slices is None:
        slices = twap_schedule(total_qty, len(bars))
    if sum(slices) != total_qty:
        raise ValueError("slices must sum to total_qty")
    if len(slices) > len(bars):
        raise ValueError("cannot have more slices than bars")

    arrival_price = bars[0]["open"]
    fills: list[dict] = []
    pending = 0  # unfilled shares carried from earlier slices
    for i, bar in enumerate(bars):
        want = pending + (slices[i] if i < len(slices) else 0)
        if want <= 0:
            continue
        cap = int(bar["volume"] * participation_cap)
        fill_qty = min(want, cap)
        if fill_qty > 0:
            fills.append({
                "bar": i,
                "bar_start_ns": bar["bar_start_ns"],
                "qty": fill_qty,
                "price": bar["close"],
            })
        pending = want - fill_qty
    # Whatever is left in `pending` after the last bar stays unfilled
    # and lowers the fill rate; it is never silently dropped.

    filled_qty = sum(f["qty"] for f in fills)
    if filled_qty == 0:
        return {
            "side": side,
            "total_qty": total_qty,
            "filled_qty": 0,
            "fill_rate": 0.0,
            "avg_fill_price": None,
            "arrival_price": arrival_price,
            "interval_vwap": None,
            "implementation_shortfall_bps": None,
            "vwap_slippage_bps": None,
            "fills": fills,
        }
    notional = sum(f["qty"] * f["price"] for f in fills)
    avg_price = notional / filled_qty
    traded_bars = [bars[f["bar"]] for f in fills]
    vol = sum(b["volume"] for b in traded_bars)
    interval_vwap = (
        sum(b["close"] * b["volume"] for b in traded_bars) / vol if vol else None
    )
    return {
        "side": side,
        "total_qty": total_qty,
        "filled_qty": filled_qty,
        "fill_rate": filled_qty / total_qty,
        "avg_fill_price": avg_price,
        "arrival_price": arrival_price,
        "interval_vwap": interval_vwap,
        "implementation_shortfall_bps": _signed_cost_bps(
            side, avg_price, arrival_price
        ),
        "vwap_slippage_bps": (
            _signed_cost_bps(side, avg_price, interval_vwap)
            if interval_vwap
            else None
        ),
        "fills": fills,
    }


def market_impact_bps(
    qty: int, avg_daily_volume: int, volatility_bps: float, gamma: float = 10.0
) -> float:
    """Square-root-law market-impact estimate, in basis points.

    impact = gamma * volatility * sqrt(qty / ADV). gamma is a
    calibration constant (default 10, a common textbook value); it is a
    parameter, not a claim about any real market.
    """
    if qty <= 0:
        raise ValueError("qty must be positive")
    if avg_daily_volume <= 0:
        raise ValueError("avg_daily_volume must be positive")
    if volatility_bps < 0:
        raise ValueError("volatility_bps must not be negative")
    if gamma < 0:
        raise ValueError("gamma must not be negative")
    return gamma * volatility_bps * math.sqrt(qty / avg_daily_volume)


def execution_summary(
    bars: list[dict],
    total_qty: int,
    side: str,
    avg_daily_volume: int,
    volatility_bps: float,
    schedule: str = "twap",
) -> dict:
    """One-call agency execution report: simulate, then add the impact estimate.

    schedule is "twap" (equal slices over the bars) or "vwap" (slices
    proportional to bar volume). The impact estimate is reported next
    to the realised shortfall so a researcher can compare expected
    against realised cost.
    """
    if schedule == "twap":
        slices = twap_schedule(total_qty, len(bars))
    elif schedule == "vwap":
        slices = vwap_schedule(total_qty, [b["volume"] for b in bars])
    else:
        raise ValueError("schedule must be 'twap' or 'vwap'")
    result = simulate_execution(bars, total_qty, side, slices=slices)
    result["schedule"] = schedule
    result["estimated_impact_bps"] = market_impact_bps(
        total_qty, avg_daily_volume, volatility_bps
    )
    return result
