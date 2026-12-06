"""Cross-asset market-risk analytics (VaR, stress testing, daily exposure).

See ``portfolio.py``, ``stress.py`` and ``report.py``. All demo data is
synthetic and seeded; nothing here describes a real portfolio.
"""

from .portfolio import ASSET_CLASSES, Portfolio, Position
from .report import daily_exposure_report, write_report_json, write_scenario_csv
from .stress import STRESS_SCENARIOS, apply_scenario, run_all_scenarios, worst_scenario

__all__ = [
    "ASSET_CLASSES",
    "Portfolio",
    "Position",
    "STRESS_SCENARIOS",
    "apply_scenario",
    "daily_exposure_report",
    "run_all_scenarios",
    "worst_scenario",
    "write_report_json",
    "write_scenario_csv",
]
