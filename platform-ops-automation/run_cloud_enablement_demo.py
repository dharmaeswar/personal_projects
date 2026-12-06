"""Demo for the Cloud Operations Enablement layer (ops.cloud_enablement):
a Terraform Enterprise workspace run with policy checks, a GitHub
Enterprise CI/CD pipeline run, Vault-style secret leases, Teleport-style
short-lived access grants, the 24x7 on-call rotation, compliance control
reporting and multi-datacenter capacity headroom.

All data is synthetic and local. No Terraform binary is invoked, no
GitHub/Vault/Teleport service is contacted, and no real infrastructure
is described.
"""

from datetime import datetime

from ops.cloud_enablement import (
    apply_run,
    capacity_check,
    check_access,
    compliance_report,
    current_on_call,
    demo_config,
    grant_access,
    issue_lease,
    lease_status,
    on_call_roster,
    page,
    pipeline_run,
    pipeline_summary,
    plan_run,
    policy_check,
    run_summary,
)

NOW = datetime(2026, 12, 6, 12, 0, 0)


def main():
    config = demo_config()

    planned = plan_run(config["workspace"], config["changes"])
    run = apply_run(planned, policy_check(planned))
    print("Terraform Enterprise run:", run_summary(run))
    for check in run["checks"]:
        print(f"  [{check['status']}] {check['name']}: {check['detail']}")

    pipe = pipeline_run(config["pipeline"])
    print("GitHub Enterprise CI/CD:", pipeline_summary(pipe))

    store = {}
    issue_lease(store, "secret/db-password", 24, NOW)
    print("Vault lease secret/db-password:",
          lease_status(store, "secret/db-password", NOW))

    grants = []
    grant_access(grants, "ana", "db-admin", "prod-db", 60, NOW)
    print("Teleport access ana -> prod-db:",
          "allowed" if check_access(grants, "ana", "prod-db", NOW)
          else "denied")

    roster = on_call_roster()
    primary, secondary = current_on_call(roster, "Mon")
    print(f"On-call Mon: primary {primary}, secondary {secondary}")
    page_record = page("elevated 5xx from web platform", roster, "Wed")
    print("Page escalation:", " -> ".join(page_record["escalation"]))

    report = compliance_report(config["controls"])
    print(f"Compliance: {report['passed']}/{report['total']} controls pass "
          f"({report['pass_rate']:.0%})")
    for cluster in capacity_check(config["clusters"]):
        print(f"Capacity {cluster['name']} ({cluster['location']}): "
              f"{cluster['used_pct']}% used, {cluster['headroom_pct']}% "
              f"headroom [{cluster['status']}]")


if __name__ == "__main__":
    main()
