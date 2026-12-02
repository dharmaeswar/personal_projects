"""Tests for burn-rate alerting and remediation planning: the burn-rate
math, the page/ticket thresholds, the rule that a single spiky hour
never pages on its own, remediation mapping, the confirmation and
dry-run guards, and the capacity projection.
"""

from __future__ import annotations

import pytest

from deployment_guardrails.burn_alerts import (
    BurnAlert,
    BurnObservation,
    RemediationAction,
    burn_rate,
    capacity_projection,
    evaluate_burn,
    execute,
    plan_remediation,
    projected_exhaustion_hours,
)


def obs(service: str, window_hours: int, availability: float, slo: float) -> BurnObservation:
    return BurnObservation(
        service=service, window_hours=window_hours, availability=availability, slo_target=slo
    )


def test_burn_rate_on_schedule_is_one() -> None:
    # SLO 99.9%, availability exactly at the SLO: error rate equals budget.
    assert burn_rate(0.999, 0.999) == 1.0


def test_burn_rate_above_slo_is_below_one() -> None:
    # Availability better than the SLO: budget is being saved, not spent.
    assert burn_rate(0.999, 0.9995) == 0.5


def test_burn_rate_fast_burn() -> None:
    # SLO 99.5%, availability 92.8% in the window: error rate 7.2% vs
    # budget 0.5% -> 14.4x burn.
    assert burn_rate(0.995, 0.928) == 14.4


def test_burn_rate_perfect_availability_is_zero() -> None:
    assert burn_rate(0.999, 1.0) == 0.0


def test_burn_rate_rejects_bad_inputs() -> None:
    with pytest.raises(ValueError):
        burn_rate(1.0, 0.999)
    with pytest.raises(ValueError):
        burn_rate(0.999, 1.2)
    with pytest.raises(ValueError):
        burn_rate(0.999, -0.1)


def test_page_needs_both_fast_and_sustained_windows() -> None:
    alerts = evaluate_burn(
        "billing-worker",
        [
            obs("billing-worker", 1, 0.9200, 0.995),
            obs("billing-worker", 6, 0.9650, 0.995),
            obs("billing-worker", 72, 0.9931, 0.995),
        ],
    )
    assert len(alerts) == 1
    assert alerts[0].severity == "page"
    assert "14.4" in alerts[0].reason or "16.0" in alerts[0].reason


def test_single_spiky_hour_never_pages() -> None:
    # 1h burn is extreme but the 6h window is healthy: no page, and the
    # 72h window is also healthy, so no ticket either.
    alerts = evaluate_burn(
        "checkout-api",
        [
            obs("checkout-api", 1, 0.9200, 0.999),
            obs("checkout-api", 6, 0.9992, 0.999),
            obs("checkout-api", 72, 0.9995, 0.999),
        ],
    )
    assert alerts == []


def test_slow_burn_files_ticket_not_page() -> None:
    alerts = evaluate_burn(
        "search-api",
        [
            obs("search-api", 1, 0.9985, 0.999),
            obs("search-api", 6, 0.9990, 0.999),
            obs("search-api", 72, 0.9982, 0.999),
        ],
    )
    assert len(alerts) == 1
    assert alerts[0].severity == "ticket"
    assert alerts[0].recommended_action == "capacity_review"


def test_healthy_service_raises_nothing() -> None:
    alerts = evaluate_burn(
        "payments-api",
        [
            obs("payments-api", 1, 0.9996, 0.999),
            obs("payments-api", 6, 0.9994, 0.999),
            obs("payments-api", 72, 0.9991, 0.999),
        ],
    )
    assert alerts == []


def test_page_takes_precedence_over_ticket() -> None:
    alerts = evaluate_burn(
        "billing-worker",
        [
            obs("billing-worker", 1, 0.9200, 0.995),
            obs("billing-worker", 6, 0.9650, 0.995),
            obs("billing-worker", 72, 0.9900, 0.995),
        ],
    )
    assert len(alerts) == 1
    assert alerts[0].severity == "page"


def test_observations_for_other_services_are_ignored() -> None:
    alerts = evaluate_burn(
        "checkout-api",
        [
            obs("billing-worker", 1, 0.9200, 0.995),
            obs("billing-worker", 6, 0.9650, 0.995),
            obs("checkout-api", 1, 0.9996, 0.999),
            obs("checkout-api", 6, 0.9992, 0.999),
            obs("checkout-api", 72, 0.9995, 0.999),
        ],
    )
    assert alerts == []


def test_projected_exhaustion_hours() -> None:
    # Full budget, burn 2x: gone in half the 30-day window (360h).
    assert projected_exhaustion_hours(100.0, 2.0) == 360.0
    # Half the budget left at 2x burn: 180h.
    assert projected_exhaustion_hours(50.0, 2.0) == 180.0
    # Burn at or below 1.0: the budget survives the window.
    assert projected_exhaustion_hours(100.0, 1.0) is None
    assert projected_exhaustion_hours(100.0, 0.5) is None


def test_projected_exhaustion_rejects_bad_inputs() -> None:
    with pytest.raises(ValueError):
        projected_exhaustion_hours(120.0, 2.0)
    with pytest.raises(ValueError):
        projected_exhaustion_hours(50.0, 0.0)


def test_plan_remediation_page_after_deploy_is_rollback() -> None:
    alert = BurnAlert(service="billing-worker", severity="page", reason="fast burn")
    action = plan_remediation(alert, recent_deploy=True)
    assert action.action == "rollback"
    assert action.dry_run is True


def test_plan_remediation_page_without_deploy_is_scale_out() -> None:
    alert = BurnAlert(service="billing-worker", severity="page", reason="fast burn")
    action = plan_remediation(alert, recent_deploy=False)
    assert action.action == "scale_out"


def test_plan_remediation_ticket_is_capacity_review() -> None:
    alert = BurnAlert(service="search-api", severity="ticket", reason="slow burn")
    action = plan_remediation(alert, recent_deploy=True)
    assert action.action == "capacity_review"


def test_execute_needs_confirmation() -> None:
    action = RemediationAction(
        service="billing-worker", action="rollback", reason="fast burn", confirmed=False
    )
    result = execute(action)
    assert result["applied"] is False
    assert "confirmation required" in result["reason"]


def test_execute_dry_run_never_applies() -> None:
    action = RemediationAction(
        service="billing-worker",
        action="rollback",
        reason="fast burn",
        dry_run=True,
        confirmed=True,
    )
    result = execute(action)
    assert result["applied"] is False
    assert result["simulated"] is True


def test_execute_is_always_simulated() -> None:
    action = RemediationAction(
        service="billing-worker",
        action="scale_out",
        reason="fast burn",
        dry_run=False,
        confirmed=True,
    )
    result = execute(action)
    assert result["simulated"] is True
    assert "no real infrastructure" in result["reason"]


def test_capacity_projection_growth_pushes_burn_over_one() -> None:
    # Availability 99.82% vs SLO 99.9%: burn 1.8 already; +25% traffic
    # grows the error rate to 0.225%, burn 2.25, budget gone in ~13.3 days.
    result = capacity_projection(0.9982, 0.999, 25.0)
    # Projected availability is 0.99775, which stores as 0.99774999... in
    # float and rounds to 0.9977 at 4 decimals; the burn rate is computed
    # from the unrounded error rate, so it stays exact at 2.25.
    assert result["projected_availability"] == 0.9977
    assert result["projected_burn_rate"] == 2.25
    assert result["days_until_budget_exhausted"] == 13.3


def test_capacity_projection_healthy_service_survives() -> None:
    result = capacity_projection(0.9995, 0.999, 10.0)
    assert result["projected_burn_rate"] == 0.55
    assert result["days_until_budget_exhausted"] is None


def test_capacity_projection_rejects_bad_inputs() -> None:
    with pytest.raises(ValueError):
        capacity_projection(1.2, 0.999, 10.0)
    with pytest.raises(ValueError):
        capacity_projection(0.999, 0.999, -5.0)
