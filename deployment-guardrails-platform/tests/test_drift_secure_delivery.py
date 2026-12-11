from deployment_guardrails.drift_secure_delivery import (
    check_branch_protection, delivery_gate, detect_drift, scan_secrets)

GOOD_BRANCH = {"protected": True, "required_approvals": 2,
               "code_owner_review": True,
               "required_status_checks": ["ci/test", "ci/security-scan"],
               "allow_force_push": False, "dismiss_stale_approvals": True}


def test_no_drift_when_states_match():
    cfg = {"replicas": 3, "image": "app:1.2.3", "env": {"LOG_LEVEL": "info"}}
    report = detect_drift(cfg, dict(cfg, env={"LOG_LEVEL": "info"}))
    assert not report.has_drift


def test_drift_reports_added_removed_changed_with_paths():
    desired = {"replicas": 3, "resources": {"cpu": "500m"}, "region": "us-east-1"}
    observed = {"replicas": 5, "resources": {"cpu": "500m"}, "debug": True}
    report = detect_drift(desired, observed)
    assert report.added == ["debug"]
    assert report.removed == ["region"]
    assert report.changed == [{"path": "replicas", "desired": 3, "observed": 5}]


def test_secret_values_never_echoed_in_drift():
    report = detect_drift({"db": {"password": "hunter2-real"}},
                          {"db": {"password": "other-real-value"}})
    assert report.changed[0]["desired"] == "***"
    assert "hunter2" not in str(report.to_dict())


def test_scan_secrets_masks_and_skips_placeholders():
    text = ("aws_key = AKIAIOSFODNN7REALKEY\n"
            "password = changeme\n"
            "token: vault:secret/prod\n")
    findings = scan_secrets(text)
    assert [f["kind"] for f in findings] == ["aws_access_key"]
    assert "AKIAIOSFODNN7REALKEY" not in findings[0]["excerpt"]


def test_scan_secrets_finds_private_key_and_assignment():
    text = "-----BEGIN RSA PRIVATE KEY-----\napi_key = 'sk-live-1234567890'\n"
    kinds = {f["kind"] for f in scan_secrets(text)}
    assert kinds == {"private_key_header", "generic_assignment"}


def test_branch_protection_clean_policy_passes():
    assert check_branch_protection(GOOD_BRANCH) == []


def test_branch_protection_flags_every_gap():
    violations = check_branch_protection({"allow_force_push": True})
    assert len(violations) == 6


def test_gate_passes_when_all_clean():
    cfg = {"replicas": 3}
    result = delivery_gate(cfg, dict(cfg), "stages: [test, deploy]", GOOD_BRANCH)
    assert result["verdict"] == "pass" and result["blocking_reasons"] == []


def test_gate_blocks_on_drift_secrets_and_branch():
    result = delivery_gate({"replicas": 3}, {"replicas": 9},
                           "password = 'real-password-123'", {})
    assert result["verdict"] == "block"
    assert len(result["blocking_reasons"]) >= 3


def test_drift_waiver_must_be_recorded():
    waived = delivery_gate({"replicas": 3}, {"replicas": 4}, "", GOOD_BRANCH,
                           drift_waiver="planned scale-up, ticket OPS-12")
    assert waived["verdict"] == "pass" and waived["drift"]["has_drift"]
    blank = delivery_gate({"replicas": 3}, {"replicas": 4}, "", GOOD_BRANCH,
                          drift_waiver="   ")
    assert blank["verdict"] == "block"
