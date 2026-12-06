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

    # AT&T layer (added for AT&T Senior Data/AI Engineering R-127780):
    # desktop flows, governance, virtual desktops, data connectivity,
    # dashboard, and Copilot agents.
    from bizhub import (
        CopilotAgent,
        Dashboard,
        DeploymentPipeline,
        DesktopPool,
        Environment,
        Gateway,
        build_demo_store,
        build_invoice_flow,
        package_executable,
        install_package_on_machine,
    )

    # Desktop flow: pull an invoice total out of the billing portal.
    flow = build_invoice_flow()
    print("Desktop flow:", flow.run("demo-run-1", inputs={"account_id": "AC-1042"}))

    # Governance: DLP blocks Twitter in prod; a maker may not change DLP;
    # the pipeline promotes dev -> test, then an admin approves prod.
    env = Environment("att-prod", "prod", owner="automation-admins")
    env.add_member("amy", "maker")
    env.add_member("boss", "admin")
    print("DLP check (twitter):", env.check_flow(["dataverse", "twitter"]))
    pipe = DeploymentPipeline("invoice-automation")
    pipe.promote("amy", "maker")
    print("Pipeline stage:", pipe.promote("boss", "admin"))

    # Virtual desktops: provision a pool, package the PAD runtime update,
    # and test-install it on one machine.
    pool = DesktopPool("pad-pool", image="win11-pad-2.4")
    pool.provision(2)
    pkg = package_executable("pad-runtime", "2.4.1", "fake-binary-bytes")
    machine = pool.machines["pad-pool-001"]
    print("Package test:", install_package_on_machine(machine, pkg))
    print("Disk report:", pool.disk_report())
    gw = Gateway("onprem-gw-01")
    print("Gateway route:", gw.route("dataverse", env))

    # Data connectivity + dashboard: seeded Dataverse run table, Power BI
    # shaped summary (5 runs, 4 completed, 1 failed, 80.0% success).
    print("Automation dashboard:", Dashboard(build_demo_store()).summary())

    # Copilot agent: answers a failed-flow question, escalates a human ask.
    copilot = CopilotAgent()
    print("Copilot (flow failed):", copilot.reply("My flow failed again this morning"))
    print("Copilot (human):", copilot.reply("Can I speak to a human?"))
    print("Copilot escalation rate:", copilot.escalation_rate(), "%")


if __name__ == "__main__":
    main()
