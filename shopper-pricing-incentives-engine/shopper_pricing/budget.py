"""Contribution-profit budget guard for incentive spend.

The team owns roughly a third of contribution profit, so incentive
spend is capped: total boosts in a window may not exceed
`budget_rate` of the window's contribution profit. Requests are
allocated highest-score first; a request that would breach the cap
is partially funded only when a partial boost is still meaningful
(>= $1.00), otherwise it is denied with a reason. Every decision is
recorded, so spend can be audited against the cap afterwards.
"""
from dataclasses import dataclass, field
from decimal import Decimal, ROUND_HALF_UP

CENT = Decimal("0.01")
MIN_PARTIAL = Decimal("1.00")


@dataclass
class BudgetDecision:
    zone_id: str
    requested: Decimal
    granted: Decimal
    status: str  # "granted", "partial", "denied"
    reason: str


@dataclass
class BudgetGuard:
    contribution_profit: Decimal
    budget_rate: Decimal = Decimal("0.10")
    spent: Decimal = Decimal("0.00")
    decisions: list = field(default_factory=list)

    @property
    def cap(self) -> Decimal:
        return (self.contribution_profit * self.budget_rate).quantize(
            CENT, rounding=ROUND_HALF_UP)

    @property
    def remaining(self) -> Decimal:
        return max(Decimal("0.00"), self.cap - self.spent)

    def allocate(self, requests):
        """requests: list of (zone_id, amount, score). Highest score first."""
        ordered = sorted(requests, key=lambda r: r[2], reverse=True)
        out = []
        for zone_id, amount, score in ordered:
            amount = Decimal(str(amount))
            if amount <= 0:
                d = BudgetDecision(zone_id, amount, Decimal("0.00"),
                                   "denied", "Non-positive request.")
            elif amount <= self.remaining:
                self.spent += amount
                d = BudgetDecision(zone_id, amount, amount, "granted",
                                   f"Within cap ${self.cap}; ${self.remaining} left.")
            elif self.remaining >= MIN_PARTIAL:
                granted = self.remaining
                self.spent += granted
                d = BudgetDecision(zone_id, amount, granted, "partial",
                                   f"Cap ${self.cap} reached; partial ${granted} granted.")
            else:
                d = BudgetDecision(zone_id, amount, Decimal("0.00"), "denied",
                                   f"Cap ${self.cap} exhausted; ${self.remaining} left.")
            self.decisions.append(d)
            out.append(d)
        return out
