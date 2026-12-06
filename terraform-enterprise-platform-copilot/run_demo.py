"""Demo: draft a module with the copilot, check it, and provision it."""

from platform_copilot import (
    Platform,
    draft_module_call,
    evaluate_azure,
    explain_plan,
    render_azure_plan,
    render_ci_workflow,
    render_plan,
    suggest_fixes,
    validate_workflow,
)

if __name__ == "__main__":
    draft = draft_module_call("I need a private S3 bucket for team data")
    print(draft["explanation"])
    print(draft["hcl"])
    print()

    plan = render_plan("s3-private-bucket", tags={"owner": "data-team"})
    print(explain_plan(plan))
    print()

    platform = Platform()
    result = platform.request("demo-001", "s3-private-bucket", tags={"owner": "data-team"})
    print("provision:", result["status"])
    if result["evaluation"]["violations"]:
        for fix in suggest_fixes(result["evaluation"]):
            print(f"  {fix['policy']}: {fix['violation']} -> {fix['fix']}")
    print("audit entries:", len(platform.audit()))
    print()

    # Multi-cloud: an Azure network and a Datadog monitor, same flow.
    azure = draft_module_call("set up an Azure virtual network")
    print(azure["explanation"])
    azure_plan = render_plan("azure-vnet", region="eastus", tags={"owner": "data-team"})
    print(explain_plan(azure_plan))
    azure_result = platform.request(
        "demo-002", "azure-vnet", region="eastus", tags={"owner": "data-team"}
    )
    print("provision:", azure_result["status"])

    monitor = render_plan("datadog-monitor", tags={"owner": "data-team"})
    print(explain_plan(monitor))
    monitor_result = platform.request(
        "demo-003", "datadog-monitor", tags={"owner": "data-team"}
    )
    print("provision:", monitor_result["status"])
    silent = platform.request(
        "demo-004",
        "datadog-monitor",
        inputs={"notify_channel": ""},
        tags={"owner": "data-team"},
    )
    print("silent monitor provision:", silent["status"])
    print("audit entries:", len(platform.audit()))

    print()
    print("== Azure track: AKS plan passes policy ==")
    aks = render_azure_plan("aks-cluster", tags={"owner": "platform-team"})
    print("aks plan passed:", evaluate_azure(aks)["passed"])
    bad_vault = render_azure_plan("key-vault", inputs={"purge_protection_enabled": False})
    print("key-vault without purge protection violations:",
          len(evaluate_azure(bad_vault)["violations"]))
    print()
    print("== CI workflow: all required checks present ==")
    print("missing checks:", validate_workflow(render_ci_workflow()))
    print(render_ci_workflow().splitlines()[0])
