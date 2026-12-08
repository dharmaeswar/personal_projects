"""End-to-end demo: a fleet of 8 RHEL 8 servers, one patch plan, hardening,
AWS checks, monitoring, backup verification, ITIL records and a playbook run.
All data is synthetic.
"""

from rhel_ops.inventory import FleetInventory, Server
from rhel_ops.patching import PatchPlan
from rhel_ops.hardening import run_hardening_checks, hardening_score
from rhel_ops.aws_workloads import run_workload_checks
from rhel_ops.monitoring import MetricSample, summarize
from rhel_ops.backup import BackupPolicy, BackupState, backup_report
from rhel_ops.incidents import Record, RecordStore
from rhel_ops.ansible import Playbook, Task


def build_fleet():
    fleet = FleetInventory()
    for i in range(1, 9):
        env = "prod" if i <= 5 else "staging"
        fleet.add(Server(
            hostname=f"rhel8-app-{i:02d}",
            environment=env,
            rhel_version="8",
            region="us-east-1",
            availability_zone=f"us-east-1{'a' if i % 2 else 'b'}",
            instance_type="m6i.large",
            ebs_volumes=[{"volume_id": f"vol-{i:03d}", "encrypted": True}],
            vpc_id="vpc-1234abcd",
            subnet_id=f"subnet-{i:04d}",
            iam_role="app-server-role",
        ))
        fleet.transition(f"rhel8-app-{i:02d}", "active")
    return fleet


def good_config():
    return {
        "ssh": {"permit_root_login": "no", "password_authentication": "no",
                "protocol": 2},
        "selinux": "enforcing",
        "firewalld_running": True,
        "running_services": ["sshd", "chronyd"],
        "kernel_params": {
            "net.ipv4.ip_forward": "0",
            "net.ipv4.conf.all.accept_redirects": "0",
            "net.ipv4.conf.all.send_redirects": "0",
            "kernel.randomize_va_space": "2",
        },
    }


def good_workload():
    return {
        "instance_type": "m6i.large",
        "ebs_volumes": [{"volume_id": "vol-001", "encrypted": True}],
        "tags": {"Owner": "ops", "Environment": "prod",
                 "CostCenter": "CC-100"},
        "security_groups": [{"group_id": "sg-1", "ingress": [
            {"port": 443, "cidr": "0.0.0.0/0"},
            {"port": 22, "cidr": "10.0.0.0/8"}]}],
        "iam_role": {"access_keys": [{"key_id": "AKIA1", "age_days": 12}],
                     "policies": [{"action": "ec2:Describe*", "resource": "*"}]},
        "cloudwatch_alarms": ["CPUUtilization", "DiskSpaceUtilization",
                              "StatusCheckFailed"],
        "autoscaling": {"min": 2, "desired": 3, "max": 6, "is_prod": True},
    }


def main():
    fleet = build_fleet()
    print(f"Fleet: {fleet.count()} servers, "
          f"{len(fleet.active_servers())} active")

    plan = PatchPlan("PP-2026-12-01",
                     [f"rhel8-app-{i:02d}" for i in range(1, 9)],
                     "RHSA-2026-1201")
    health = {f"rhel8-app-{i:02d}": True for i in range(1, 9)}
    report = plan.run(health)
    print(f"Patch plan {report['plan_id']}: {report['status']}, "
          f"applied {len(report['applied'])}, "
          f"rolled back {len(report['rolled_back'])}")

    _, passed, failed = run_hardening_checks(good_config())
    print(f"Hardening: {len(passed)} passed, {len(failed)} failed "
          f"(score {hardening_score(good_config())})")

    findings = run_workload_checks(good_workload())
    bad = [f for f in findings if not f.passed]
    print(f"AWS workload checks: {len(findings) - len(bad)}/{len(findings)} "
          f"passed")

    samples = [MetricSample(f"rhel8-app-{i:02d}", 42.0, 61.0, 55.0)
               for i in range(1, 9)]
    samples.append(MetricSample("rhel8-app-03", 91.0, 62.0, 55.0))
    summary = summarize(samples)
    print(f"Monitoring: {summary['healthy']}/{summary['hosts']} healthy, "
          f"{len(summary['alerts'])} alerts")

    policy = BackupPolicy("daily-ebs-snapshots", 24, 24, 30)
    states = [BackupState(f"rhel8-app-{i:02d}", 5.0, 12.0, 7)
              for i in range(1, 9)]
    breport = backup_report(policy, states)
    print(f"Backup/DR: {breport['compliant']}/{breport['hosts']} compliant")

    store = RecordStore()
    inc = store.add(Record("INC-1001", "incident", "P2",
                           "High CPU on rhel8-app-03"))
    inc.transition("in_progress").add_cmdb_update(
        "rhel8-app-03: CPU alert linked")
    chg = store.add(Record("CHG-2001", "change", "P3",
                           "Apply RHSA-2026-1201 to prod fleet"))
    chg.transition("approved")
    print(f"ITIL: {store.count()} records, "
          f"{len(store.open_records())} open, "
          f"{len(store.breached(now_hour=10.0))} SLA breaches at hour 10")

    playbook = Playbook(
        "rhel8-baseline",
        host_groups={"all": [f"rhel8-app-{i:02d}" for i in range(1, 9)],
                     "web": ["rhel8-app-01", "rhel8-app-02"]},
        handlers=["restart sshd"])
    playbook.add_task(Task("Install patches", "dnf", "all",
                           {"name": "*", "state": "latest"}))
    playbook.add_task(Task("Harden sshd config", "template", "all",
                           {"src": "sshd_config.j2",
                            "dest": "/etc/ssh/sshd_config"},
                           notify="restart sshd"))
    playbook.add_task(Task("Ensure chronyd running", "service", "all",
                           {"name": "chronyd", "state": "started"}))
    problems = playbook.validate()
    print(f"Playbook {playbook.name!r}: validation "
          f"{'clean' if not problems else problems}")
    changed, _ = playbook.run("rhel8-app-01")
    changed2, _ = playbook.run("rhel8-app-01")
    print(f"Playbook run on rhel8-app-01: first run {changed} changed, "
          f"second run {changed2} changed (idempotent)")


if __name__ == "__main__":
    main()
