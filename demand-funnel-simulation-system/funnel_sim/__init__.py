"""Demand Funnel Simulation System."""

from .funnel import (
    FunnelParams,
    FunnelResult,
    Reservation,
    generate_reservations,
    run_replications,
    simulate_funnel,
)
from .scenarios import Scenario, rank_scenarios, run_scenarios_parallel
from .optimize import search_scenarios
from .validate import validate_against_realized
from .service import run_many, run_scenario, search, to_json, validate_run

__all__ = [
    "FunnelParams",
    "FunnelResult",
    "Reservation",
    "Scenario",
    "generate_reservations",
    "rank_scenarios",
    "run_many",
    "run_replications",
    "run_scenario",
    "run_scenarios_parallel",
    "search",
    "search_scenarios",
    "simulate_funnel",
    "to_json",
    "validate_against_realized",
    "validate_run",
]
