"""Demo: draft a module with the copilot, check it, and provision it."""

from platform_copilot import Platform, draft_module_call, explain_plan, render_plan, suggest_fixes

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
