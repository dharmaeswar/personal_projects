"""Demo: build the CFE portfolio and print the monthly CFE report.

Prints the governed monthly summary — energy-weighted CFE %, wind /
solar / grid MWh, and coverage — plus the quality-check outcome, so a
reader can see exactly what the reporting suite would publish.
"""

from __future__ import annotations

from wind_forecast.cfe_reporting import (
    build_portfolio_frame,
    cfe_quality_checks,
    cfe_report,
    semantic_model,
)
from wind_forecast.data import generate_wind_farm_data
from wind_forecast.load import generate_load_data


def main() -> None:
    wind = generate_wind_farm_data(days=180, seed=42)
    load = generate_load_data(days=180, seed=123)
    portfolio = build_portfolio_frame(wind, load)
    checks = cfe_quality_checks(portfolio)
    print(
        f"Portfolio: {checks['rows']} hourly rows, "
        f"{checks['quarantined_rows']} quarantined, "
        f"{checks['missing_hours']} missing hours, passed={checks['passed']}"
    )
    print(cfe_report(portfolio))
    model = semantic_model()
    print("Semantic model measures: " + ", ".join(model["measures"]))


if __name__ == "__main__":
    main()
