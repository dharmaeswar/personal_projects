"""Runner: multi-window burn-rate alerts + remediation plans for the fleet.

For each demo service in services.json, builds synthetic 1h / 6h / 72h
availability windows from the service's overall availability (the
windows are hand-written demo numbers, not observed traffic), evaluates
burn rates against the service's SLO, and prints any page/ticket alerts
with the planned remediation step. Nothing is executed: every action
is shown as a dry-run plan.

Usage:  python run_burn_alerts.py
"""

from __future__ import annotations

from deployment_guardrails.burn_alerts import (
    BurnObservation,
    evaluate_burn,
    execute,
    plan_remediation,
    projected_exhaustion_hours,
)

# Synthetic demo windows per service: (1h, 6h, 72h) availability.
# billing-worker is mid-incident (fast burn), search-api is slowly
# spending its budget, the other two are healthy.
DEMO_WINDOWS = {
    "checkout-api": (0.9996, 0.9992, 0.9995),
    "search-api": (0.9985, 0.9990, 0.9982),
    "billing-worker": (0.9200, 0.9650, 0.9931),
    "payments-api": (0.9996, 0.9994, 0.9991),
}

# Whether the service had a recent deploy (synthetic demo fact).
RECENT_DEPLOY = {
    "checkout-api": False,
    "search-api": False,
    "billing-worker": True,
    "payments-api": False,
}


def main() -> int:
    import json
    from pathlib import Path

    root = Path(__file__).resolve().parent
    config = json.loads((root / "services.json").read_text())
    budgets = {s["service"]: s["error_budget_remaining_pct"] for s in config["services"]}

    pages = tickets = 0
    for service, windows in DEMO_WINDOWS.items():
        slo = next(s["slo_target"] for s in config["services"] if s["service"] == service)
        observations = [
            BurnObservation(service, hours, avail, slo)
            for hours, avail in zip((1, 6, 72), windows)
        ]
        burns = " / ".join(f"{o.window_hours}h {o.burn}x" for o in observations)
        print(f"{service} (SLO {slo * 100:.1f}%): burn {burns}")
        alerts = evaluate_burn(service, observations)
        if not alerts:
            print("  no alert")
            continue
        for alert in alerts:
            if alert.severity == "page":
                pages += 1
            else:
                tickets += 1
            print(f"  {alert.severity.upper()}: {alert.reason}")
            worst = max(alert.windows, key=lambda o: o.burn)
            if budgets[service] <= 0:
                print("  error budget already exhausted")
            else:
                hours = projected_exhaustion_hours(budgets[service], worst.burn)
                if hours is None:
                    print("  error budget survives the 30-day window at this burn rate")
                else:
                    print(f"  error budget exhausted in ~{hours}h at this burn rate")
            action = plan_remediation(alert, RECENT_DEPLOY[service])
            result = execute(action)
            print(
                f"  remediation plan: {action.action} ({action.reason}) "
                f"-> applied={result['applied']}, {result['reason']}"
            )
    print(f"\nAlerts: {pages} page, {tickets} ticket")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
