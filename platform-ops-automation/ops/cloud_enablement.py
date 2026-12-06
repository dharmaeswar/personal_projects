"""Cloud Operations Enablement layer for the Platform Ops Automation
demo project.

Models the platform side of Adobe's Cloud Operations Enablement
Services team (Software Development Engineer 3, R173821, Lehi UT):
Terraform Enterprise workspace runs with policy checks, GitHub
Enterprise CI/CD pipeline runs, Vault-style secret leases, Teleport-
style short-lived privileged-access grants, a 24x7 on-call rotation
with escalation, compliance control reporting (FedRAMP / SOC2 /
ISO27001 / HIPAA / PCI), and multi-datacenter / multi-cloud capacity
headroom.

All inputs are plain dicts and demo data — no Terraform binary is
invoked, no GitHub/Vault/Teleport service is contacted, no real
infrastructure is described, and no production operations experience
is claimed. The cryptography here is bookkeeping only: leases and
grants are records with expiry times, not real tokens.
"""

from datetime import datetime, timedelta

APPROVED_REGIONS = {"aws": {"us-west-2", "us-east-1"},
                    "azure": {"westus2", "eastus"}}
MONTHLY_COST_CAP_USD = 5000
REQUIRED_TAGS = ("env", "owner", "costcenter")
COMPLIANCE_FRAMEWORKS = ("FedRAMP", "SOC2", "ISO27001", "HIPAA", "PCI")


def demo_workspace():
    """A Terraform Enterprise workspace for a shared platform service."""
    return {
        "name": "platform-ops-prod",
        "organization": "adobe-demo",
        "cloud": "aws",
        "region": "us-west-2",
        "variables": {"instance_count": 3, "instance_type": "m6i.large"},
        "tags": {"env": "prod", "owner": "cloud-ops", "costcenter": "cc-100"},
    }


def plan_run(workspace, changes):
    """Plan a Terraform run. `changes` is a dict with resource counts,
    e.g. {"add": 2, "change": 1, "destroy": 0} and "monthly_cost_usd".
    Returns a run record with status "planned"."""
    return {
        "workspace": workspace["name"],
        "cloud": workspace["cloud"],
        "region": workspace["region"],
        "tags": dict(workspace["tags"]),
        "changes": dict(changes),
        "status": "planned",
        "checks": [],
    }


def policy_check(run):
    """Policy checks over a planned run: required tags, approved
    region, no public ingress, monthly cost cap. Returns a list of
    check dicts with `name`, `status` ("pass"/"fail") and `detail`."""
    checks = []
    missing = [t for t in REQUIRED_TAGS if t not in run["tags"]]
    checks.append({
        "name": "required-tags",
        "status": "pass" if not missing else "fail",
        "detail": ("all required tags present" if not missing
                   else f"missing tags: {', '.join(missing)}"),
    })
    approved = APPROVED_REGIONS.get(run["cloud"], set())
    checks.append({
        "name": "approved-region",
        "status": "pass" if run["region"] in approved else "fail",
        "detail": (f"region {run['region']} approved" if run["region"] in approved
                   else f"region {run['region']} not approved for {run['cloud']}"),
    })
    checks.append({
        "name": "no-public-ingress",
        "status": "pass" if not run["changes"].get("public_ingress") else "fail",
        "detail": ("no public ingress in plan" if not run["changes"].get("public_ingress")
                   else "plan opens public ingress"),
    })
    cost = run["changes"].get("monthly_cost_usd", 0)
    checks.append({
        "name": "monthly-cost-cap",
        "status": "pass" if cost <= MONTHLY_COST_CAP_USD else "fail",
        "detail": (f"monthly cost ${cost} within ${MONTHLY_COST_CAP_USD} cap"
                   if cost <= MONTHLY_COST_CAP_USD
                   else f"monthly cost ${cost} exceeds ${MONTHLY_COST_CAP_USD} cap"),
    })
    return checks


def apply_run(run, checks):
    """Apply a planned run only when every policy check passes.
    Returns the run record with status "applied" or "blocked"."""
    run = dict(run)
    run["checks"] = list(checks)
    failed = [c["name"] for c in checks if c["status"] != "pass"]
    run["status"] = "applied" if not failed else "blocked"
    run["blocked_by"] = failed
    return run


def run_summary(run):
    """One-line summary of a Terraform Enterprise run."""
    changes = run["changes"]
    return (f"{run['workspace']}: {run['status']} "
            f"(+{changes.get('add', 0)} ~{changes.get('change', 0)} "
            f"-{changes.get('destroy', 0)})")


def demo_pipeline():
    """A GitHub Enterprise CI/CD pipeline: test, build, validate,
    deploy. Each stage has a name and a `succeeds` flag for the demo."""
    return {
        "name": "platform-ops-ci",
        "repository": "platform-ops-automation",
        "stages": [
            {"name": "test", "succeeds": True},
            {"name": "build", "succeeds": True},
            {"name": "validate-manifests", "succeeds": True},
            {"name": "deploy", "succeeds": True},
        ],
    }


def pipeline_run(pipeline):
    """Run pipeline stages in order; stop at the first failure.
    Returns a run record with per-stage results and overall status."""
    results = []
    status = "success"
    for stage in pipeline["stages"]:
        if status != "success":
            results.append({"stage": stage["name"], "status": "skipped"})
            continue
        if stage["succeeds"]:
            results.append({"stage": stage["name"], "status": "passed"})
        else:
            results.append({"stage": stage["name"], "status": "failed",
                            "detail": f"stage {stage['name']} failed"})
            status = "failed"
    return {"pipeline": pipeline["name"], "status": status,
            "stages": results}


def pipeline_summary(run):
    passed = sum(1 for s in run["stages"] if s["status"] == "passed")
    return f"{run['pipeline']}: {run['status']} ({passed}/{len(run['stages'])} stages passed)"


def issue_lease(store, path, ttl_hours, now):
    """Issue a Vault-style secret lease. `store` is a dict of leases;
    `now` is a datetime. Returns the lease record."""
    lease = {"path": path, "issued_at": now.isoformat(),
             "expires_at": (now + timedelta(hours=ttl_hours)).isoformat(),
             "ttl_hours": ttl_hours, "revoked": False}
    store[path] = lease
    return lease


def lease_status(store, path, now):
    """Status of a lease: "active", "expired" or "revoked"; "missing"
    when no lease exists for the path."""
    lease = store.get(path)
    if lease is None:
        return "missing"
    if lease["revoked"]:
        return "revoked"
    if now >= datetime.fromisoformat(lease["expires_at"]):
        return "expired"
    return "active"


def renew_lease(store, path, extra_hours, now):
    """Extend an active lease. Raises ValueError for a missing,
    expired or revoked lease."""
    if lease_status(store, path, now) != "active":
        raise ValueError(f"cannot renew lease {path}: "
                         f"status is {lease_status(store, path, now)}")
    lease = store[path]
    lease["expires_at"] = (
        datetime.fromisoformat(lease["expires_at"])
        + timedelta(hours=extra_hours)).isoformat()
    lease["ttl_hours"] += extra_hours
    return lease


def revoke_lease(store, path):
    """Revoke a lease. Raises KeyError when no lease exists."""
    store[path]["revoked"] = True
    return store[path]


def grant_access(grants, identity, role, target, ttl_minutes, now):
    """Grant Teleport-style short-lived privileged access. Returns
    the grant record."""
    grant = {"identity": identity, "role": role, "target": target,
             "issued_at": now.isoformat(),
             "expires_at": (now + timedelta(minutes=ttl_minutes)).isoformat(),
             "revoked": False}
    grants.append(grant)
    return grant


def check_access(grants, identity, target, now):
    """True only when a live, unexpired, unrevoked grant covers the
    identity and target. Expired grants never authorize access."""
    for grant in grants:
        if grant["identity"] != identity or grant["target"] != target:
            continue
        if grant["revoked"]:
            continue
        if now >= datetime.fromisoformat(grant["expires_at"]):
            continue
        return True
    return False


def on_call_roster():
    """A weekly 24x7 on-call rotation: one primary and one secondary
    per day, plus a manager escalation target."""
    return {
        "primary": {"Mon": "ana", "Tue": "ben", "Wed": "ana", "Thu": "cara",
                    "Fri": "ben", "Sat": "dana", "Sun": "dana"},
        "secondary": {"Mon": "ben", "Tue": "ana", "Wed": "cara", "Thu": "ana",
                      "Fri": "cara", "Sat": "ana", "Sun": "ben"},
        "manager": "erin",
    }


def current_on_call(roster, day):
    """Return (primary, secondary) for a weekday name like "Mon"."""
    return roster["primary"][day], roster["secondary"][day]


def page(incident, roster, day, ack_minutes=15):
    """Page the on-call for an incident. The primary has `ack_minutes`
    to acknowledge; the record shows the escalation path primary ->
    secondary -> manager. Returns the page record."""
    primary, secondary = current_on_call(roster, day)
    return {"incident": incident, "day": day, "primary": primary,
            "secondary": secondary, "manager": roster["manager"],
            "ack_minutes": ack_minutes,
            "escalation": [primary, secondary, roster["manager"]]}


def compliance_report(controls):
    """Summarize compliance controls. Each control is a dict with
    `framework` (one of COMPLIANCE_FRAMEWORKS), `control` (id) and
    `status` ("pass"/"fail"). Returns per-framework counts and an
    overall pass rate."""
    by_framework = {f: {"pass": 0, "fail": 0} for f in COMPLIANCE_FRAMEWORKS}
    for control in controls:
        by_framework[control["framework"]][control["status"]] += 1
    total = len(controls)
    passed = sum(c["status"] == "pass" for c in controls)
    return {"by_framework": by_framework, "total": total, "passed": passed,
            "pass_rate": (passed / total if total else 0.0)}


def capacity_check(clusters):
    """Check multi-datacenter / multi-cloud capacity headroom. Each
    cluster has `name`, `location`, `capacity` and `used` units.
    Flags clusters over 80% used. Returns a list of per-cluster
    results with `headroom_pct` and `status` ("ok"/"tight")."""
    results = []
    for cluster in clusters:
        used_pct = (cluster["used"] / cluster["capacity"] * 100
                    if cluster["capacity"] else 0.0)
        results.append({
            "name": cluster["name"],
            "location": cluster["location"],
            "used_pct": round(used_pct, 1),
            "headroom_pct": round(100 - used_pct, 1),
            "status": "tight" if used_pct > 80 else "ok",
        })
    return results


def demo_config():
    """The full demo setup used by run_cloud_enablement_demo.py."""
    return {
        "workspace": demo_workspace(),
        "changes": {"add": 2, "change": 1, "destroy": 0,
                    "monthly_cost_usd": 3200},
        "pipeline": demo_pipeline(),
        "controls": [
            {"framework": "FedRAMP", "control": "AC-2", "status": "pass"},
            {"framework": "FedRAMP", "control": "AU-2", "status": "pass"},
            {"framework": "SOC2", "control": "CC6.1", "status": "pass"},
            {"framework": "SOC2", "control": "CC7.2", "status": "fail"},
            {"framework": "ISO27001", "control": "A.12.4", "status": "pass"},
            {"framework": "HIPAA", "control": "164.312", "status": "pass"},
            {"framework": "PCI", "control": "3.4", "status": "pass"},
        ],
        "clusters": [
            {"name": "lehi-dc-1", "location": "Lehi datacenter",
             "capacity": 100, "used": 62},
            {"name": "aws-us-west-2", "location": "AWS us-west-2",
             "capacity": 200, "used": 175},
            {"name": "azure-westus2", "location": "Azure westus2",
             "capacity": 120, "used": 48},
        ],
    }


if __name__ == "__main__":
    config = demo_config()
    planned = plan_run(config["workspace"], config["changes"])
    run = apply_run(planned, policy_check(planned))
    print(run_summary(run))
    pipe = pipeline_run(config["pipeline"])
    print(pipeline_summary(pipe))
    report = compliance_report(config["controls"])
    print(f"compliance: {report['passed']}/{report['total']} controls pass "
          f"({report['pass_rate']:.0%})")
    for cluster in capacity_check(config["clusters"]):
        print(f"{cluster['name']}: {cluster['used_pct']}% used, "
              f"{cluster['headroom_pct']}% headroom [{cluster['status']}]")
