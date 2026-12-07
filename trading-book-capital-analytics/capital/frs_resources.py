"""Financial Resources & Strategy (FRS) analytics.

The funding / collateral / margin / capital / liquidity work a Strats
team does for an Institutional Securities Group: price the funding a
trade consumes, allocate scarce collateral where it saves the most,
measure the margin benefit of netting across CCPs, watch exposures
against limits, and attribute RWA and capital to the businesses that
consume them.

Everything here is a deliberately simplified teaching model over the
synthetic book in `trades.py` — no real market data, no real
counterparty, no real funding curve. The simplifications are labelled
where they matter. Funding spreads are flat inputs, the embedded
option in a callable funding trade is valued with a one-step call
model over a deterministic rate scenario set, and haircuts are inputs
rather than calibrated risk measures.
"""

from __future__ import annotations

from dataclasses import dataclass

from .capital import capital, rwa
from .trades import Trade

# ---------------------------------------------------------------------------
# Funding trades and the liquidity valuation adjustment (LVA)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class FundingTrade:
    """A secured funding trade (e.g. a repo / term funding leg).

    `funding_spread_bps` is the spread over the risk-free rate paid to
    fund the position. A callable trade carries embedded optionality:
    at `call_date_years` the borrower may repay early if the funding
    rate then is below `call_rate` — the funding stops and the
    remaining spread is never paid.
    """

    trade_id: str
    notional: float  # USD funded
    maturity_years: float
    funding_spread_bps: float
    callable: bool = False
    call_date_years: float = 0.0
    call_rate: float = 0.0  # funding rate below which the trade is called


def call_probability(trade: FundingTrade, scenario_rates: list[float]) -> float:
    """Share of deterministic rate scenarios in which the trade is called.

    A non-callable trade is never called; an empty scenario set means
    no information, so the call probability is 0.
    """
    if not trade.callable or not scenario_rates:
        return 0.0
    called = sum(1 for r in scenario_rates if r < trade.call_rate)
    return called / len(scenario_rates)


def expected_funded_life(trade: FundingTrade, scenario_rates: list[float]) -> float:
    """Expected years the funding stays outstanding.

    p_call * call_date + (1 - p_call) * maturity. A non-callable trade
    always runs to maturity.
    """
    p = call_probability(trade, scenario_rates)
    return p * trade.call_date_years + (1.0 - p) * trade.maturity_years


def liquidity_valuation_adjustment(
    trade: FundingTrade,
    expected_exposure: float,
    scenario_rates: list[float],
) -> float:
    """LVA: funding cost of carrying the expected exposure over the trade's life.

    LVA = spread * expected exposure * expected funded life. The
    callable trade's shorter expected life is what prices the embedded
    optionality — the funding that is never paid because the trade is
    called early.
    """
    spread = trade.funding_spread_bps / 10_000.0
    life = expected_funded_life(trade, scenario_rates)
    return spread * expected_exposure * life


def embedded_option_value(
    trade: FundingTrade,
    expected_exposure: float,
    scenario_rates: list[float],
) -> float:
    """Value of the embedded call option: LVA saved by being able to call.

    LVA of the same trade as if it were non-callable, minus its LVA
    with the call. Zero for a non-callable trade.
    """
    plain = FundingTrade(
        trade_id=trade.trade_id,
        notional=trade.notional,
        maturity_years=trade.maturity_years,
        funding_spread_bps=trade.funding_spread_bps,
    )
    return (
        liquidity_valuation_adjustment(plain, expected_exposure, scenario_rates)
        - liquidity_valuation_adjustment(trade, expected_exposure, scenario_rates)
    )


# ---------------------------------------------------------------------------
# Collateral allocation under liquidity stress
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class NettingSet:
    """One netting set's collateral need.

    `haircut` is the fraction of posted collateral value lost to the
    haircut in normal conditions; `stressed_haircut` is the same under
    a liquidity-stress scenario. `funding_cost_bps` is what a dollar of
    uncollateralised exposure costs to fund — the ranking metric for
    where scarce collateral goes first.
    """

    set_id: str
    exposure: float  # USD exposure to collateralise
    haircut: float
    stressed_haircut: float
    funding_cost_bps: float


def allocate_collateral(
    sets: list[NettingSet],
    collateral_pool: float,
    stress: bool = False,
) -> dict:
    """Allocate a collateral pool across netting sets, highest funding cost first.

    A dollar of collateral posted to a set covers (1 - haircut) dollars
    of exposure. Sets are filled in descending funding-cost order until
    the pool runs out. Returns the per-set allocation, the funding cost
    saved (allocated exposure * funding cost), and the unmet exposure.
    Under stress the haircuts rise, so the same pool covers less.
    """
    ranked = sorted(sets, key=lambda s: s.funding_cost_bps, reverse=True)
    remaining = max(collateral_pool, 0.0)
    allocation: dict[str, float] = {}
    covered: dict[str, float] = {}
    for s in ranked:
        haircut = s.stressed_haircut if stress else s.haircut
        effective = 1.0 - haircut
        if effective <= 0.0 or remaining <= 0.0:
            allocation[s.set_id] = 0.0
            covered[s.set_id] = 0.0
            continue
        need = s.exposure / effective  # collateral needed to cover fully
        posted = min(need, remaining)
        allocation[s.set_id] = posted
        covered[s.set_id] = posted * effective
        remaining -= posted
    unmet = sum(s.exposure - covered[s.set_id] for s in sets)
    saved = sum(
        covered[s.set_id] * s.funding_cost_bps / 10_000.0 for s in sets
    )
    return {
        "allocation": allocation,
        "covered_exposure": covered,
        "funding_cost_saved": saved,
        "unmet_exposure": max(unmet, 0.0),
        "collateral_left": remaining,
        "stress": stress,
    }


# ---------------------------------------------------------------------------
# Cross-CCP margin netting
# ---------------------------------------------------------------------------


def separate_ccp_margin(exposures: dict[str, float], margin_rates: dict[str, float]) -> float:
    """Total margin with no cross-CCP netting: sum of |exposure| * rate per CCP."""
    return sum(abs(e) * margin_rates[ccp] for ccp, e in exposures.items())


def cross_ccp_margin(exposures: dict[str, float], margin_rates: dict[str, float]) -> float:
    """Margin when CCP exposures net: |net exposure| charged at the highest rate.

    Offsetting positions across CCPs cancel in the net exposure, which
    is the cross-margining benefit. The highest rate is used on the net
    figure, so the result is conservative — no benefit is claimed from
    rate differences, only from netting.
    """
    if not exposures:
        return 0.0
    net = sum(exposures.values())
    return abs(net) * max(margin_rates[ccp] for ccp in exposures)


def cross_margin_benefit(exposures: dict[str, float], margin_rates: dict[str, float]) -> float:
    """Fraction of separate-CCP margin saved by cross-margining, in [0, 1)."""
    separate = separate_ccp_margin(exposures, margin_rates)
    if separate <= 0:
        return 0.0
    return 1.0 - cross_ccp_margin(exposures, margin_rates) / separate


# ---------------------------------------------------------------------------
# Exposure monitoring against limits
# ---------------------------------------------------------------------------


def exposure_vs_limits(exposures: dict[str, float], limits: dict[str, float]) -> list[dict]:
    """Per-business exposure against its limit, with utilisation and breach flag.

    A breach is exposure strictly above the limit. Businesses missing
    from `limits` are reported with no limit (limit None, breach False)
    rather than silently dropped.
    """
    rows = []
    for business in sorted(set(exposures) | set(limits)):
        exposure = exposures.get(business, 0.0)
        limit = limits.get(business)
        utilisation = exposure / limit if limit else None
        rows.append(
            {
                "business": business,
                "exposure": exposure,
                "limit": limit,
                "utilisation": utilisation,
                "breach": limit is not None and exposure > limit,
            }
        )
    return rows


# ---------------------------------------------------------------------------
# RWA and capital attribution by business
# ---------------------------------------------------------------------------


def rwa_attribution(trades: list[Trade]) -> dict[str, dict[str, float]]:
    """RWA and capital (8%) per desk, each desk treated as its own book.

    Attribution is per-desk: the desk's own trades drive its RWA, so a
    desk head sees the capital their business consumes. Per-desk RWAs
    do not sum to the whole-book RWA, because the whole book nets
    across desks and the desk views do not.
    """
    out: dict[str, dict[str, float]] = {}
    for desk in sorted({t.desk for t in trades}):
        desk_trades = [t for t in trades if t.desk == desk]
        desk_rwa = rwa(desk_trades)
        out[desk] = {"rwa": desk_rwa, "capital": capital(desk_trades)}
    return out
