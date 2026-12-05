"""Yield management: nameplate pricing and incentive optimization.

Ford-style yield problem, on the same pricing-and-incentives idea as
the rest of this engine: a vehicle nameplate has a base price, a unit
cost, a base demand at that price, and a price elasticity of demand.
An incentive tactic (cash rebate, APR subvention, lease cash) lowers
the effective price a buyer pays and costs the business per unit
sold. The optimizer grid-searches price moves and tactics to maximize
total contribution profit, subject to a production cap per nameplate
and a total production cap across the portfolio.

All money is Decimal; all demand figures are synthetic and seeded.
"""
from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP

CENT = Decimal("0.01")
ZERO = Decimal("0.00")


def _money(value):
    return Decimal(str(value)).quantize(CENT, rounding=ROUND_HALF_UP)


@dataclass(frozen=True)
class Nameplate:
    name: str
    base_price: Decimal      # MSRP the buyer pays before incentives
    unit_cost: Decimal       # build + delivery cost per unit
    base_demand: int         # units demanded per period at base_price
    elasticity: float        # % demand change per 1% price change (negative)
    production_cap: int      # max units that can be built per period

    def __post_init__(self):
        if self.base_price <= 0 or self.unit_cost < 0:
            raise ValueError("base_price must be positive, unit_cost non-negative")
        if self.base_demand < 0 or self.production_cap < 0:
            raise ValueError("base_demand and production_cap must not be negative")
        if self.elasticity > 0:
            raise ValueError("elasticity must be zero or negative for a normal good")


@dataclass(frozen=True)
class IncentiveTactic:
    name: str
    price_cut: Decimal       # how much the buyer's effective price falls
    cost_per_unit: Decimal   # what the tactic costs the business per unit sold

    def __post_init__(self):
        if self.price_cut < 0 or self.cost_per_unit < 0:
            raise ValueError("price_cut and cost_per_unit must not be negative")


NO_INCENTIVE = IncentiveTactic("No incentive", ZERO, ZERO)


@dataclass(frozen=True)
class PricingPlan:
    nameplate: str
    price: Decimal
    tactic: str
    demand: int
    units_sold: int
    revenue: Decimal
    contribution: Decimal
    margin_per_unit: Decimal
    effective_price: Decimal = Decimal("0.00")


def forecast_demand(plate, price):
    """Units demanded at `price`, from the elasticity around base price."""
    price = Decimal(str(price))
    if price <= 0:
        raise ValueError("price must be positive")
    change = (price - plate.base_price) / plate.base_price
    demand = plate.base_demand * (1 + plate.elasticity * float(change))
    return max(0, int(round(demand)))


def evaluate_plan(plate, price, tactic=NO_INCENTIVE):
    """One price + tactic combination: demand, capped units, profit."""
    price = _money(price)
    effective_price = price - tactic.price_cut
    if effective_price <= 0:
        raise ValueError("incentive cut must leave a positive effective price")
    demand = forecast_demand(plate, effective_price)
    units = min(demand, plate.production_cap)
    margin = effective_price - plate.unit_cost - tactic.cost_per_unit
    revenue = _money(effective_price * units)
    contribution = _money(margin * units)
    return PricingPlan(plate.name, price, tactic.name, demand, units,
                       revenue, contribution, _money(margin), effective_price)


def optimize_nameplate(plate, tactics, price_steps_pct=(-5, -4, -3, -2, -1, 0, 1, 2, 3, 4, 5)):
    """Grid-search price moves (percent of base price) x tactics.

    Returns the highest-contribution plan. Ties break toward the
    smaller price move, then toward the cheaper tactic.
    """
    best = None
    for step in sorted(price_steps_pct, key=abs):
        price = _money(plate.base_price * (1 + Decimal(str(step)) / 100))
        for tactic in sorted(tactics, key=lambda t: t.cost_per_unit):
            plan = evaluate_plan(plate, price, tactic)
            if best is None or plan.contribution > best.contribution:
                best = plan
    return best


def compare_tactics(plate, tactics):
    """Same price, each tactic: which incentive buys the most profit."""
    return sorted((evaluate_plan(plate, plate.base_price, t) for t in tactics),
                  key=lambda p: p.contribution, reverse=True)


def optimize_portfolio(plates, tactics, total_production_cap):
    """Best plan per nameplate, then production allocated by margin.

    Each nameplate's best plan is computed first. If the plans' units
    exceed the total production cap, units are taken from the lowest
    margin-per-unit nameplate first (its demand is simply unmet) until
    the cap is met. Returns (plans, total_contribution).
    """
    plans = [optimize_nameplate(p, tactics) for p in plates]
    total_units = sum(p.units_sold for p in plans)
    if total_units <= total_production_cap:
        return plans, sum((p.contribution for p in plans), ZERO)
    over = total_units - total_production_cap
    adjusted = []
    for plan in sorted(plans, key=lambda p: p.margin_per_unit):
        cut = min(over, plan.units_sold)
        over -= cut
        units = plan.units_sold - cut
        adjusted.append(PricingPlan(
            plan.nameplate, plan.price, plan.tactic, plan.demand, units,
            _money(plan.effective_price * units),
            _money(plan.margin_per_unit * units), plan.margin_per_unit,
            plan.effective_price))
    # Restore the input order for a stable report.
    order = {p.name: i for i, p in enumerate(plates)}
    adjusted.sort(key=lambda p: order[p.nameplate])
    return adjusted, sum((p.contribution for p in adjusted), ZERO)


def demo():
    """Seeded 3-nameplate portfolio: base case vs optimized case."""
    plates = [
        Nameplate("F-150", Decimal("45000"), Decimal("38000"), 12000, -1.8, 12000),
        Nameplate("Escape", Decimal("32000"), Decimal("27000"), 9000, -2.2, 9000),
        Nameplate("Mustang Mach-E", Decimal("42000"), Decimal("36000"), 5000, -2.5, 5000),
    ]
    tactics = [
        NO_INCENTIVE,
        IncentiveTactic("Cash rebate $1,500", Decimal("1500"), Decimal("1500")),
        IncentiveTactic("APR subvention", Decimal("1200"), Decimal("900")),
        IncentiveTactic("Lease cash $1,000", Decimal("1000"), Decimal("1000")),
    ]
    base = [evaluate_plan(p, p.base_price) for p in plates]
    plans, total = optimize_portfolio(plates, tactics, 24000)
    return {"base": base, "optimized": plans,
            "base_total": sum((p.contribution for p in base), ZERO),
            "optimized_total": total}
