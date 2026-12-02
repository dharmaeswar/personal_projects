"""Demo: render one incident RCA for the guardrails platform.

Run: python3 run_rca.py
"""

from __future__ import annotations

from deployment_guardrails.rca import (
    ActionItem,
    Incident,
    TimelineEvent,
    render_rca,
    validate_incident,
)


def main() -> None:
    incident = Incident(
        id="INC-1042",
        service="checkout",
        severity="sev2",
        title="Checkout deploys blocked after canary stall",
        detected_at="2026-12-01T09:15:00",
        resolved_at="2026-12-01T10:05:00",
        impact=(
            "Checkout deploys were blocked for 50 minutes while the "
            "canary sat at 5%; no customer traffic was affected."
        ),
        root_cause=(
            "The canary stage stalled at 5% because the new template "
            "omitted the readiness probe, so the rollout never got a "
            "healthy signal to proceed."
        ),
        timeline=[
            TimelineEvent(
                "2026-12-01T09:15:00",
                "on-call",
                "Paged: canary stuck at 5% for 20 minutes.",
            ),
            TimelineEvent(
                "2026-12-01T09:30:00",
                "on-call",
                "Found the template had no readiness probe.",
            ),
            TimelineEvent(
                "2026-12-01T10:05:00",
                "on-call",
                "Rolled back to the previous version; canary cleared.",
            ),
        ],
        contributing_factors=[
            "Template review did not check health checks.",
            "The canary had no timeout, so it sat stalled instead of failing fast.",
        ],
        failed_guardrails=["Missing readiness health check"],
        action_items=[
            ActionItem(
                owner="platform-team",
                action="Roll back the bad template",
                due="2026-12-01",
            ),
        ],
    )
    problems = validate_incident(incident)
    print(f"Validation problems: {problems or 'none'}")
    print()
    print(render_rca(incident))


if __name__ == "__main__":
    main()
