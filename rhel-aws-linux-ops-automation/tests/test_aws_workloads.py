from rhel_ops.aws_workloads import (
    check_ec2, check_security_group, check_iam_role,
    check_cloudwatch_alarms, check_autoscaling, run_workload_checks,
)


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


def test_good_workload_passes_all():
    findings = run_workload_checks(good_workload())
    assert all(f.passed for f in findings)
    assert len(findings) == 9  # 3 ec2 + 1 sg + 2 iam + 1 cw + 2 asg


def test_unencrypted_ebs_fails_high():
    wl = good_workload()
    wl["ebs_volumes"] = [{"volume_id": "vol-9", "encrypted": False}]
    bad = [f for f in check_ec2(wl) if not f.passed]
    assert len(bad) == 1
    assert bad[0].check == "ec2-ebs-encrypted" and bad[0].severity == "high"


def test_disallowed_instance_type_fails():
    wl = good_workload()
    wl["instance_type"] = "p4d.24xlarge"
    bad = [f for f in check_ec2(wl) if not f.passed]
    assert any(f.check == "ec2-instance-type-allowed" for f in bad)


def test_missing_tags_flagged():
    wl = good_workload()
    wl["tags"] = {"Owner": "ops"}
    bad = [f for f in check_ec2(wl) if not f.passed]
    assert any(f.check == "ec2-required-tags" for f in bad)


def test_public_ssh_ingress_fails():
    sg = {"group_id": "sg-2", "ingress": [
        {"port": 22, "cidr": "0.0.0.0/0"}]}
    bad = [f for f in check_security_group(sg) if not f.passed]
    assert len(bad) == 1
    assert bad[0].check == "sg-no-public-sensitive-ports"


def test_public_https_is_fine():
    sg = {"group_id": "sg-3", "ingress": [
        {"port": 443, "cidr": "0.0.0.0/0"}]}
    assert all(f.passed for f in check_security_group(sg))


def test_stale_iam_key_fails():
    role = {"access_keys": [{"key_id": "AKIA9", "age_days": 120}],
            "policies": []}
    bad = [f for f in check_iam_role(role) if not f.passed]
    assert any(f.check == "iam-no-stale-access-keys" for f in bad)


def test_wildcard_admin_policy_fails():
    role = {"access_keys": [],
            "policies": [{"action": "*", "resource": "*"}]}
    bad = [f for f in check_iam_role(role) if not f.passed]
    assert any(f.check == "iam-no-wildcard-admin" for f in bad)


def test_missing_cloudwatch_alarm_flagged():
    bad = [f for f in check_cloudwatch_alarms(
        {"cloudwatch_alarms": ["CPUUtilization"]}) if not f.passed]
    assert len(bad) == 1
    assert "DiskSpaceUtilization" in bad[0].detail


def test_autoscaling_desired_outside_range_fails():
    bad = [f for f in check_autoscaling(
        {"min": 2, "desired": 9, "max": 6, "is_prod": True})
        if not f.passed]
    assert any(f.check == "asg-size-sane" for f in bad)


def test_prod_autoscaling_min_zero_fails():
    bad = [f for f in check_autoscaling(
        {"min": 0, "desired": 0, "max": 4, "is_prod": True})
        if not f.passed]
    assert any(f.check == "asg-prod-min-one" for f in bad)
