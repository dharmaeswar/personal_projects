"""Quantify the business value of an FDE engagement (value-based scoping).

A Deployment Strategist must turn a customer's multi-million-dollar problem
into numbers before any engineering starts: current cost (TCO), the value a
pilot can unlock, and the ROI of the full rollout. All inputs are explicit
and every figure is reproducible from the inputs — no hidden assumptions.
"""

from dataclasses import dataclass, field


@dataclass
class ValueDriver:
    """One quantified source of value, e.g. hours saved or errors avoided."""
    name: str
    annual_units: float          # e.g. analyst-hours saved per year
    unit_value_usd: float        # dollars per unit
    confidence: float = 0.8      # 0..1, how sure the customer is of the number

    def __post_init__(self):
        if not 0.0 <= self.confidence <= 1.0:
            raise ValueError("confidence must be between 0 and 1")
        if self.annual_units < 0 or self.unit_value_usd < 0:
            raise ValueError("units and unit value must be non-negative")

    @property
    def gross_annual_value(self) -> float:
        return self.annual_units * self.unit_value_usd

    @property
    def risk_adjusted_value(self) -> float:
        return self.gross_annual_value * self.confidence


@dataclass
class ValueCase:
    """The full value case for one engagement: TCO, value drivers, ROI."""
    customer: str
    current_annual_tco_usd: float
    pilot_cost_usd: float
    full_rollout_cost_usd: float
    drivers: list = field(default_factory=list)

    def add_driver(self, driver: ValueDriver) -> None:
        self.drivers.append(driver)

    @property
    def total_gross_value(self) -> float:
        return sum(d.gross_annual_value for d in self.drivers)

    @property
    def total_risk_adjusted_value(self) -> float:
        return sum(d.risk_adjusted_value for d in self.drivers)

    @property
    def pilot_roi(self) -> float:
        """Risk-adjusted annual value divided by pilot cost (>1 pays back)."""
        if self.pilot_cost_usd <= 0:
            raise ValueError("pilot cost must be positive")
        return self.total_risk_adjusted_value / self.pilot_cost_usd

    @property
    def payback_months(self) -> float:
        """Months for the pilot's risk-adjusted value to cover its cost."""
        monthly = self.total_risk_adjusted_value / 12.0
        if monthly <= 0:
            return float("inf")
        return self.pilot_cost_usd / monthly

    def is_ten_million_problem(self) -> bool:
        """The JD's bar: the customer problem should be worth $10M+."""
        return self.total_gross_value >= 10_000_000

    def summary(self) -> dict:
        return {
            "customer": self.customer,
            "current_annual_tco_usd": self.current_annual_tco_usd,
            "total_gross_annual_value_usd": round(self.total_gross_value, 2),
            "total_risk_adjusted_annual_value_usd": round(
                self.total_risk_adjusted_value, 2),
            "pilot_cost_usd": self.pilot_cost_usd,
            "pilot_roi": round(self.pilot_roi, 2),
            "payback_months": round(self.payback_months, 1),
            "is_10m_plus_problem": self.is_ten_million_problem(),
        }
