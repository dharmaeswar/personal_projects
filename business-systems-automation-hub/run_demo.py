"""Demo: hire-to-provision, invoice triage, and build-vs-buy, end to end."""

from bizhub import (
    ChangeGate,
    IncidentTracker,
    IntegrationSLO,
    InvoiceTriageAgent,
    OnboardingAgent,
    ResilienceCheck,
    ToolServer,
    build_registry,
    evaluate,
    evaluate_burn_rate,
    health_summary,
    reliability_dashboard,
)
from bizhub.observability import Metrics, Tracer
from bizhub.sync import SyncEngine


def main():
    registry = build_registry()
    tracer, metrics = Tracer(), Metrics()
    engine = SyncEngine(registry, tracer=tracer, metrics=metrics)
    server = ToolServer(registry, engine, tracer=tracer)

    print("Systems:", server.call_tool("systems.list", {}))

    # Hire to provision: candidate C2001 is at offer stage, so move to hired
    # (as Greenhouse would) and run the onboarding agent.
    registry["greenhouse"].update("C2001", {"stage": "hired"})
    onboarding = OnboardingAgent(registry, engine, tracer=tracer, metrics=metrics)
    first = onboarding.run("C2001", manager_id="E1000")
    print("Onboarding:", first.as_dict())
    done = onboarding.complete_after_approval("C2001", manager_id="E1000")
    print("Provisioned:", done.as_dict())

    # Invoice triage: small invoice auto-approves, large one routes to finance.
    triage = InvoiceTriageAgent(registry, tracer=tracer, metrics=metrics)
    print("Invoice INV-3002:", triage.run("INV-3002").as_dict())
    print("Invoice INV-3001:", triage.run("INV-3001").as_dict())

    # Sync an invoice into a closed-won Salesforce opportunity.
    print("Invoice sync:", engine.run_flow("invoice_to_revenue", "INV-3001"))

    # Build vs. buy for a new travel-approval workflow.
    print("Build vs buy:", evaluate("travel approvals", {
        "build": {"cost": 2, "time_to_value": 2, "fit": 5, "risk": 3},
        "configure": {"cost": 4, "time_to_value": 4, "fit": 4, "risk": 4},
        "buy": {"cost": 3, "time_to_value": 5, "fit": 3, "risk": 3},
    }))

    print("Health:", health_summary(tracer, metrics))
    print("Dead letter:", server.call_tool("sync.dead_letter", {}))

    # SRE layer (added for Home Depot Req 198670): SLO, burn rate,
    # incident triage, resilience checks, change gate, dashboard.
    slo = IntegrationSLO("hire_to_provision", target=0.99, window_runs=100)
    for _ in range(99):
        slo.record(True, latency_ms=120)
    slo.record(False, latency_ms=900)
    print("SLO:", slo.as_dict())
    print("Burn rate (1h, 2 failures in 10 runs):",
          evaluate_burn_rate(slo, 2, 10, 1))
    tracker = IncidentTracker()
    incident = tracker.open("Workday sync latency high", "sync outage",
                            systems_down=1, records_affected=40)
    incident.acknowledge("on-call")
    print("Incident:", incident.as_dict())
    # Resilience checks run on a fresh engine so the demo's earlier
    # hire-to-provision run does not make the duplicate test trivially pass.
    fresh = SyncEngine(build_registry(), tracer=Tracer(), metrics=Metrics())
    checks = ResilienceCheck(fresh, fresh.registry)
    print("Resilience:", checks.run_all())
    print("Change gate:", ChangeGate.evaluate({
        "config_reviewed": True,
        "rollback_plan": {"previous_version": "1.4",
                          "steps": ["revert config", "replay DLQ"]},
        "canary_stages": [5, 25, 50, 100],
        "error_budget_remaining": slo.error_budget_remaining,
        "open_sev1": 0,
    }))
    print("Dashboard:", reliability_dashboard([slo], tracker, metrics))


if __name__ == "__main__":
    main()
