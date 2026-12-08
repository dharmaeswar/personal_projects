"""AWS workload config checks (EC2, EBS, VPC, IAM, CloudWatch, Auto Scaling).

Checks run over plain data structures describing workloads — no live AWS
calls. Each check returns a Finding with pass/fail and severity.
"""

from dataclasses import dataclass

ALLOWED_INSTANCE_TYPES = {
    "t3.micro", "t3.small", "t3.medium", "t3.large",
    "m6i.large", "m6i.xlarge", "m6i.2xlarge",
    "c6i.large", "c6i.xlarge", "r6i.large", "r6i.xlarge",
}
SENSITIVE_PORTS = {22, 3389}
KEY_MAX_AGE_DAYS = 90


@dataclass
class Finding:
    check: str
    passed: bool
    severity: str
    detail: str


def check_ec2(workload):
    """EC2 instance: allowed type, EBS volumes encrypted, required tags."""
    findings = []
    itype = workload.get("instance_type", "")
    findings.append(Finding(
        "ec2-instance-type-allowed", itype in ALLOWED_INSTANCE_TYPES,
        "medium", f"instance_type={itype}",
    ))
    unencrypted = [v.get("volume_id", "?") for v in workload.get("ebs_volumes", [])
                   if not v.get("encrypted")]
    findings.append(Finding(
        "ec2-ebs-encrypted", not unencrypted, "high",
        f"unencrypted volumes: {', '.join(unencrypted)}" if unencrypted
        else "all EBS volumes encrypted",
    ))
    tags = workload.get("tags", {})
    missing = [t for t in ("Owner", "Environment", "CostCenter")
               if t not in tags]
    findings.append(Finding(
        "ec2-required-tags", not missing, "low",
        f"missing tags: {', '.join(missing)}" if missing else "tags complete",
    ))
    return findings


def check_security_group(sg):
    """Security group: no 0.0.0.0/0 ingress on sensitive ports."""
    findings = []
    open_ports = sorted({
        r.get("port") for r in sg.get("ingress", [])
        if r.get("cidr") == "0.0.0.0/0" and r.get("port") in SENSITIVE_PORTS
    })
    findings.append(Finding(
        "sg-no-public-sensitive-ports", not open_ports, "high",
        f"public ingress on ports: {open_ports}" if open_ports
        else "no public ingress on SSH/RDP",
    ))
    return findings


def check_iam_role(role):
    """IAM role: no access keys older than 90 days, no wildcard admin."""
    findings = []
    stale = [k.get("key_id", "?") for k in role.get("access_keys", [])
             if k.get("age_days", 0) > KEY_MAX_AGE_DAYS]
    findings.append(Finding(
        "iam-no-stale-access-keys", not stale, "high",
        f"stale keys: {', '.join(stale)}" if stale
        else "no access keys older than 90 days",
    ))
    policies = role.get("policies", [])
    wildcard = [p for p in policies if p.get("action") == "*" and
                p.get("resource") == "*"]
    findings.append(Finding(
        "iam-no-wildcard-admin", not wildcard, "high",
        "wildcard admin policy attached" if wildcard
        else "no wildcard admin policy",
    ))
    return findings


def check_cloudwatch_alarms(workload):
    """CloudWatch: CPU, disk and status-check alarms present."""
    alarms = set(workload.get("cloudwatch_alarms", []))
    missing = [a for a in ("CPUUtilization", "DiskSpaceUtilization",
                           "StatusCheckFailed") if a not in alarms]
    return [Finding(
        "cloudwatch-alarms-present", not missing, "medium",
        f"missing alarms: {', '.join(missing)}" if missing
        else "CPU, disk and status-check alarms present",
    )]


def check_autoscaling(asg):
    """Auto Scaling group: min <= desired <= max, min >= 1 in prod."""
    findings = []
    lo, want, hi = (asg.get("min", 0), asg.get("desired", 0),
                    asg.get("max", 0))
    findings.append(Finding(
        "asg-size-sane", lo <= want <= hi and hi >= 1, "high",
        f"min={lo} desired={want} max={hi}",
    ))
    findings.append(Finding(
        "asg-prod-min-one",
        (not asg.get("is_prod")) or lo >= 1, "medium",
        f"prod min={lo}",
    ))
    return findings


def run_workload_checks(workload):
    """Run all checks that apply to a workload dict; returns findings."""
    findings = []
    if "instance_type" in workload:
        findings.extend(check_ec2(workload))
    for sg in workload.get("security_groups", []):
        findings.extend(check_security_group(sg))
    if "iam_role" in workload:
        findings.extend(check_iam_role(workload["iam_role"]))
    if "cloudwatch_alarms" in workload:
        findings.extend(check_cloudwatch_alarms(workload))
    if "autoscaling" in workload:
        findings.extend(check_autoscaling(workload["autoscaling"]))
    return findings
