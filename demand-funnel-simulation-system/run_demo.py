"""End-to-end demo: baseline vs solver-optimized metering, plus validation.

Runs a baseline scenario, searches for better metering settings, and
checks the simulation against a synthetic "realized" quarter. All data is
seeded and synthetic; no real company data is used anywhere.
"""

from funnel_sim.funnel import FunnelParams, generate_reservations, run_replications, simulate_funnel
from funnel_sim.optimize import search_scenarios
from funnel_sim.validate import validate_against_realized


def main() -> None:
    reservations = generate_reservations(5000, seed=42)
    baseline = simulate_funnel(reservations, FunnelParams(seed=42))
    print("Baseline single run:", baseline.to_dict())
    print("Baseline replications:", run_replications(reservations, FunnelParams(seed=42), n_reps=50))

    best = search_scenarios(n_reservations=5000, seed=42, inventory_cap=800)
    print("Solver search:", best)

    # Synthetic "realized" quarter: same funnel, different seed, as if the
    # plan had actually run. Validation should pass because both come from
    # the same process; the point is the check itself, not a perfect score.
    realized = simulate_funnel(generate_reservations(5000, seed=42), FunnelParams(seed=123))
    check = validate_against_realized(
        baseline.weekly_delivered, realized.weekly_delivered)
    print("Validation vs realized:", check)


if __name__ == "__main__":
    main()
