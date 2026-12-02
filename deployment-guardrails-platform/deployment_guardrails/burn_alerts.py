"""Multi-window error-budget burn-rate alerting + automated remediation.

Classic SRE alerting (Google SRE workbook, multi-window multi-burn-rate):
a short fast-burn window pages only when a longer window confirms the
burn is sustained, and a long slow-burn window files a ticket before the
budget quietly runs out. Burn rate is the observed error rate divided by
the budgeted error rate: 1.0 means the budget is being spent exactly on
schedule for the window, 14.4 means it would be gone in about 2 hours.

Thresholds used here (documented, tunable):
  - page:  1h burn >= 14.4 AND 6h burn >= 6.0 (fast burn, confirmed)
  - ticket: 72h burn >= 1.0 (slow burn: budget spent faster than planned)

Remediation planning is separate from alerting on purpose: an alert
names the problem, the planner names the safest first action (roll back
a recent deploy, scale out, or open a capacity review), and nothing is
executed against real infrastructure -- every action here is a plan
recorded for a human to confirm. The demo runner shows the plan, it
does not apply it.
"""

from __future__ import annotations

from dataclasses import dataclass, field

FAST_WINDOW_HOURS = 1
SUSTAINED_WINDOW_HOURS = 6
SLOW_WINDOW_HOURS = 72

PAGE_FAST_BURN = 14.4
PAGE_SUSTAINED_BURN = 6.0
TICKET_SLOW_BURN = 1.0

BUDGET_WINDOW_DAYS = 30  # error budgets are measured over a 30-day window


def burn_rate(slo_target: float, availability: float) -> float:
    """Observed error rate divided by the budgeted error rate.

    1.0 = budget spent exactly on schedule; above 1.0 = burning too
    fast; below 1.0 = budget to spare. Availability at or above the
    SLO target gives a burn rate below 1.0, never a negative one.
    """
    if not 0.0 < slo_target < 1.0:
        raise ValueError(f"slo_target must be between 0 and 1, got {slo_target}")
    if not 0.0 <= availability <= 1.0:
        raise ValueError(f"availability must be between 0 and 1, got {availability}")
    return round((1.0 - availability) / (1.0 - slo_target), 2)


def projected_exhaustion_hours(
    remaining_budget_pct: float, rate: float, window_days: int = BUDGET_WINDOW_DAYS
) -> float | None:
    """Hours until the remaining error budget is gone at this burn rate.

    Returns None when the burn rate is 1.0 or below: the budget survives
    the window. A burn rate of 2.0 spends the budget twice as fast, so a
    full budget lasts half the window; a half-spent budget lasts a
    quarter of it. Linear projection only -- it assumes the current burn
    holds steady, which real traffic rarely does.
    """
    if not 0.0 <= remaining_budget_pct <= 100.0:
        raise ValueError(
            f"remaining_budget_pct must be between 0 and 100, got {remaining_budget_pct}"
        )
    if rate <= 0:
        raise ValueError(f"burn rate must be positive, got {rate}")
    if rate <= 1.0:
        return None
    return round((remaining_budget_pct / 100.0) * window_days * 24.0 / rate, 1)


@dataclass
class BurnObservation:
    """One service's availability measured over one window."""

    service: str
    window_hours: int
    availability: float
    slo_target: float

    @property
    def error_rate(self) -> float:
        return round(1.0 - self.availability, 4)

    @property
    def burn(self) -> float:
        return burn_rate(self.slo_target, self.availability)


@dataclass
class BurnAlert:
    """An alert raised by the burn evaluation, with its evidence."""

    service: str
    severity: str  # "page" or "ticket"
    reason: str
    windows: list[BurnObservation] = field(default_factory=list)
    recommended_action: str = ""


def evaluate_burn(service: str, observations: list[BurnObservation]) -> list[BurnAlert]:
    """Evaluate one service's burn observations; returns 0 or 1 alerts.

    A page needs BOTH windows to fire: the 1h fast burn at or above
    14.4 and the 6h sustained burn at or above 6.0. A single spiky
    hour alone never pages. A slow burn (72h at or above 1.0) files a
    ticket so the budget is not quietly spent. When a page fires it
    takes precedence: no separate ticket is raised for the same
    evaluation.
    """
    by_window = {o.window_hours: o for o in observations if o.service == service}
    fast = by_window.get(FAST_WINDOW_HOURS)
    sustained = by_window.get(SUSTAINED_WINDOW_HOURS)
    slow = by_window.get(SLOW_WINDOW_HOURS)

    if (
        fast is not None
        and sustained is not None
        and fast.burn >= PAGE_FAST_BURN
        and sustained.burn >= PAGE_SUSTAINED_BURN
    ):
        return [
            BurnAlert(
                service=service,
                severity="page",
                reason=(
                    f"fast burn {fast.burn}x over 1h and sustained burn "
                    f"{sustained.burn}x over 6h (thresholds {PAGE_FAST_BURN}x / "
                    f"{PAGE_SUSTAINED_BURN}x)"
                ),
                windows=[fast, sustained],
                recommended_action="rollback_or_scale_out",
            )
        ]
    if slow is not None and slow.burn >= TICKET_SLOW_BURN:
        return [
            BurnAlert(
                service=service,
                severity="ticket",
                reason=(
                    f"slow burn {slow.burn}x over 72h (threshold "
                    f"{TICKET_SLOW_BURN}x): error budget is being spent faster "
                    f"than planned"
                ),
                windows=[slow],
                recommended_action="capacity_review",
            )
        ]
    return []


@dataclass
class RemediationAction:
    """A planned automated-remediation step (self-healing), not yet run.

    action is one of: "rollback" (revert to the previous version),
    "scale_out" (add replicas / capacity), "shed_load" (shed non-critical
    traffic), "capacity_review" (human review, no automatic step).
    dry_run=True means the action is only ever described, never applied.
    """

    service: str
    action: str
    reason: str
    dry_run: bool = True
    confirmed: bool = False


def plan_remediation(alert: BurnAlert, recent_deploy: bool) -> RemediationAction:
    """Pick the safest first remediation step for an alert.

    A page right after a deploy points at the deploy: roll it back.
    A page with no recent deploy points at capacity: scale out. A
    ticket never triggers an automatic step; it opens a capacity
    review for a human. Unknown severities plan nothing automatic.
    """
    if alert.severity == "page":
        if recent_deploy:
            return RemediationAction(
                service=alert.service,
                action="rollback",
                reason="page-level burn started after a recent deploy; revert to the previous version first",
            )
        return RemediationAction(
            service=alert.service,
            action="scale_out",
            reason="page-level burn with no recent deploy; add replicas to relieve the saturated service",
        )
    if alert.severity == "ticket":
        return RemediationAction(
            service=alert.service,
            action="capacity_review",
            reason="slow burn: schedule a capacity review before the budget runs out; no automatic step",
        )
    return RemediationAction(
        service=alert.service,
        action="capacity_review",
        reason=f"unknown severity {alert.severity!r}; no automatic step planned",
    )


def execute(action: RemediationAction) -> dict:
    """Record what would happen for a remediation action.

    Nothing here touches real infrastructure: the platform has no
    cluster, deploy system, or cloud account. A dry-run action is only
    described. A non-dry-run action still needs explicit confirmation,
    and even then the result is a recorded plan ("simulated"), never an
    applied change. The return value always says so plainly.
    """
    if not action.confirmed:
        return {
            "service": action.service,
            "action": action.action,
            "applied": False,
            "simulated": True,
            "reason": "confirmation required: action recorded as a plan only",
        }
    if action.dry_run:
        return {
            "service": action.service,
            "action": action.action,
            "applied": False,
            "simulated": True,
            "reason": "dry run: action described, not applied",
        }
    return {
        "service": action.service,
        "action": action.action,
        "applied": True,
        "simulated": True,
        "reason": "simulated execution only: no real infrastructure was touched",
    }


def capacity_projection(
    current_availability: float,
    slo_target: float,
    traffic_growth_pct: float,
    days: int = BUDGET_WINDOW_DAYS,
) -> dict:
    """Rough capacity projection: what happens if traffic grows.

    Assumes the error rate grows in proportion to traffic -- a
    simplification, stated here so nobody mistakes it for a forecast.
    Returns the projected availability, the projected burn rate, and
    the days until the error budget is exhausted at that burn rate
    (None when the budget survives the window).
    """
    if not 0.0 <= current_availability <= 1.0:
        raise ValueError(f"current_availability must be between 0 and 1, got {current_availability}")
    if traffic_growth_pct < 0:
        raise ValueError(f"traffic_growth_pct must not be negative, got {traffic_growth_pct}")
    current_error = 1.0 - current_availability
    projected_error = current_error * (1.0 + traffic_growth_pct / 100.0)
    projected_availability = round(1.0 - projected_error, 4)
    # Burn from the unrounded projected error rate, not from the rounded
    # availability, so the two numbers cannot disagree by rounding.
    projected_burn = round(projected_error / (1.0 - slo_target), 2)
    days_left = None
    if projected_burn > 1.0:
        days_left = round(days / projected_burn, 1)
    return {
        "projected_availability": projected_availability,
        "projected_burn_rate": projected_burn,
        "days_until_budget_exhausted": days_left,
    }
