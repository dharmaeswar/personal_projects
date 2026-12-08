"""Demo: draft a module with the copilot, check it, and provision it."""

from platform_copilot import (
    CopilotAdmin,
    MCPRegistry,
    Platform,
    draft_module_call,
    evaluate_azure,
    explain_plan,
    list_templates,
    render_ansible_playbook,
    render_azure_devops_pipeline,
    render_azure_plan,
    render_ci_workflow,
    render_pipeline_template,
    render_plan,
    suggest_fixes,
    validate_azure_devops_pipeline,
    validate_pipeline,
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

    print()
    print("== DevSecOps layer: paved-road pipelines, Copilot admin, MCP registry ==")
    print("pipeline templates:", list_templates())
    pipeline = render_pipeline_template("python-service", "billing-api", "test")
    print("pipeline missing stages:", validate_pipeline(
        ["build", "test", "secret-scan", "container-scan", "sbom", "deploy"]
    ))
    print(pipeline.splitlines()[0])

    admin = CopilotAdmin()
    admin.approve_model("payments", "gpt-5")
    admin.assign_seat("payments", "seat-1", "ana@example.com")
    admin.record_usage("payments", suggestions=200, acceptances=90, chat_turns=40)
    print("copilot models for payments:", admin.models("payments"))
    print("copilot usage for payments:", admin.usage_summary("payments"))

    registry = MCPRegistry()
    registry.register_server(
        "docs-search",
        "http",
        {"search_docs": "Search the internal docs index"},
        owner="platform-team",
    )
    print("mcp call allowed:", registry.evaluate_call("docs-search", "search_docs"))
    print("mcp call denied:", registry.evaluate_call("docs-search", "delete_everything"))
    print("mcp denied calls:", len(registry.denied_calls()))

    print()
    print("== Abbott update: Azure App Service PaaS + Azure DevOps pipeline ==")
    app_plan = render_azure_plan("app-service", tags={"owner": "data-team"})
    print("app-service plan:", app_plan["module"], app_plan["version"],
          app_plan["location"], app_plan["inputs"]["runtime"],
          app_plan["inputs"]["plan_sku"])
    print("app-service plan passes policies:", evaluate_azure(app_plan)["passed"])
    pipeline = render_azure_devops_pipeline("clinical-trials-web", "azure-app-service")
    print("azure devops pipeline problems:",
          validate_azure_devops_pipeline(
              {"target": "azure-app-service", "stages": ["build", "test", "terraform-plan",
                                                         "deploy-dev", "deploy-prod"],
               "approval_required": True}))
    print(pipeline.splitlines()[0])
    print(render_ansible_playbook("build-agents", ("install-agent", "configure-agent")).splitlines()[0])
