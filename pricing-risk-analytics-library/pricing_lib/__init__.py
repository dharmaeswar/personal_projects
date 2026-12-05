"""Pricing and risk analytics library: Black-Scholes, PDE solvers, Monte
Carlo, discount curves, portfolio risk, and a research-to-production
model delivery pipeline."""

from .black_scholes import bs_greeks, bs_price, implied_vol
from .curves import DiscountCurve
from .monte_carlo import asian_mc, european_mc
from .pde import crank_nicolson_price, explicit_price
from .model_delivery import (
    DeliveryPipeline,
    GateResult,
    ModelCandidate,
    bs_candidate,
    greeks_gate,
    monitor,
    reprice_gate,
    stability_gate,
)
from .risk import (
    aggregate_greeks,
    historical_es,
    historical_var,
    parametric_var,
)

__all__ = [
    "bs_price",
    "bs_greeks",
    "implied_vol",
    "explicit_price",
    "crank_nicolson_price",
    "european_mc",
    "asian_mc",
    "DiscountCurve",
    "historical_var",
    "historical_es",
    "parametric_var",
    "aggregate_greeks",
    "ModelCandidate",
    "GateResult",
    "DeliveryPipeline",
    "bs_candidate",
    "reprice_gate",
    "greeks_gate",
    "stability_gate",
    "monitor",
]
