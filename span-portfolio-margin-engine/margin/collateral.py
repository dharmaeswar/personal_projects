"""SBL collateral loan-to-value (LTV) methodology and margin-call monitoring.

Built for the Goldman Sachs AWM Private Bank Capital Markets Methodologies
roles (Analyst 189002 / Associate 189001, Dallas): the team designs lending
values and initial margins for financial collateral and derivatives, and
manages the SBL and Margin portfolio.

All market values, haircuts and loan amounts here are synthetic and seeded.
The haircuts below are ILLUSTRATIVE methodology parameters for the demo
portfolio, not Goldman Sachs' actual haircuts or any real lender's policy.
"""

from __future__ import annotations

from dataclasses import dataclass

# Illustrative haircuts by collateral asset class (fraction of market value
# NOT counted as lending value). Chosen to reflect the usual ordering:
# investment-grade fixed income holds value best, structured notes worst.
HAIRCUTS = {
    "Equities": 0.25,
    "Fixed Income": 0.10,
    "Structured Notes": 0.35,
    "Funds": 0.20,
    "Commodities": 0.30,
}

# LTV limits for the demo portfolio. max_ltv is the underwriting ceiling
# for a new loan; maintenance_ltv is the level that triggers a margin call
# on an existing loan.
MAX_LTV = 0.70
MAINTENANCE_LTV = 0.75

# Named stress scenarios: per-asset-class price shocks applied to market
# values before haircuts. The broad sell-off combines every shock at once.
STRESS_SCENARIOS = {
    "Equities -20%": {"Equities": -0.20},
    "Commodities -30%": {"Commodities": -0.30},
    "Rates +100bp (FI -8%)": {"Fixed Income": -0.08},
    "Structured notes -25%": {"Structured Notes": -0.25},
    "Broad sell-off": {
        "Equities": -0.20,
        "Fixed Income": -0.08,
        "Structured Notes": -0.25,
        "Funds": -0.15,
        "Commodities": -0.30,
    },
}


@dataclass(frozen=True)
class CollateralPosition:
    """One collateral holding: asset class and its market value in dollars."""

    name: str
    asset_class: str
    market_value: float


def haircut(asset_class: str) -> float:
    """Haircut fraction for an asset class; unknown classes are rejected."""
    if asset_class not in HAIRCUTS:
        raise ValueError(f"unknown collateral asset class: {asset_class!r}")
    return HAIRCUTS[asset_class]


def lending_value(position: CollateralPosition) -> float:
    """Lending value = market value x (1 - haircut)."""
    return position.market_value * (1 - haircut(position.asset_class))


def build_collateral_portfolio() -> list[CollateralPosition]:
    """A synthetic UHNW collateral pool across the five JD asset classes."""
    return [
        CollateralPosition("US large-cap equities", "Equities", 4_000_000),
        CollateralPosition("IG corporate bonds", "Fixed Income", 3_000_000),
        CollateralPosition("Autocallable structured notes", "Structured Notes", 1_500_000),
        CollateralPosition("Diversified mutual funds", "Funds", 2_000_000),
        CollateralPosition("Gold and energy commodities", "Commodities", 800_000),
    ]


def portfolio_totals(positions: list[CollateralPosition]) -> dict[str, float]:
    """Total market value, total lending value and largest-class share."""
    market = sum(p.market_value for p in positions)
    lending = sum(lending_value(p) for p in positions)
    largest = max(lending_value(p) for p in positions) if positions else 0.0
    return {
        "market_value": market,
        "lending_value": lending,
        "largest_class_share": largest / lending if lending else 0.0,
    }


def portfolio_ltv(positions: list[CollateralPosition], loan: float) -> float:
    """Loan-to-value = outstanding loan / total lending value."""
    lending = sum(lending_value(p) for p in positions)
    if lending <= 0:
        raise ValueError("lending value must be positive to compute LTV")
    return loan / lending


def max_loan(positions: list[CollateralPosition], max_ltv: float = MAX_LTV) -> float:
    """Largest loan the pool supports at the underwriting LTV ceiling."""
    lending = sum(lending_value(p) for p in positions)
    return max_ltv * lending


def margin_call(
    positions: list[CollateralPosition],
    loan: float,
    maintenance_ltv: float = MAINTENANCE_LTV,
) -> float:
    """Cash or collateral top-up needed to restore LTV to maintenance.

    Zero when the loan is inside the maintenance limit; otherwise the
    amount the borrower must repay (or post in fresh collateral) so that
    loan / lending value is back at maintenance_ltv.
    """
    lending = sum(lending_value(p) for p in positions)
    return max(0.0, loan - maintenance_ltv * lending)


def stress_collateral(
    positions: list[CollateralPosition],
    loan: float,
    scenarios: dict[str, dict[str, float]] | None = None,
) -> dict[str, dict[str, float]]:
    """LTV and margin call under each named stress scenario.

    Each scenario shocks market values per asset class, then haircuts are
    re-applied to the shocked values before LTV and margin call are
    recomputed.
    """
    scenarios = STRESS_SCENARIOS if scenarios is None else scenarios
    out: dict[str, dict[str, float]] = {}
    for name, shocks in scenarios.items():
        stressed = [
            CollateralPosition(
                p.name,
                p.asset_class,
                p.market_value * (1 + shocks.get(p.asset_class, 0.0)),
            )
            for p in positions
        ]
        totals = portfolio_totals(stressed)
        out[name] = {
            "market_value": totals["market_value"],
            "lending_value": totals["lending_value"],
            "ltv": portfolio_ltv(stressed, loan),
            "margin_call": margin_call(stressed, loan),
        }
    return out


def total_margin_requirement(initial_margin: float, call: float) -> float:
    """Total requirement = derivatives initial margin + collateral margin call."""
    return initial_margin + call
