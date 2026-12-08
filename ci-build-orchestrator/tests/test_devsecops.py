"""Tests for the DevSecOps layer: secret scanning, dependency checks,
pipeline templates, capability registry, and security gates."""
import pytest

from ci_orchestrator.devsecops import (
    Capability,
    CapabilityRegistry,
    PipelineTemplate,
    check_dependencies,
    check_template,
    evaluate_gates,
    scan_secrets,
)
from ci_orchestrator.graph import BuildGraph, BuildStep


def _graph_with_kinds(kinds):
    g = BuildGraph()
    prev = None
    for i, kind in enumerate(kinds):
        name = f"step-{i}-{kind}"
        deps = [prev] if prev else []
        g.add(BuildStep(name, f"run {kind}", deps=deps, kind=kind))
        prev = name
    return g


# --- secret scanning ---

def test_scan_secrets_finds_aws_key_and_masks_it():
    findings = scan_secrets("key = AKIAIOSFODNN7EXAMPLE")
    assert len(findings) == 1
    assert findings[0]["kind"] == "aws-access-key"
    assert findings[0]["severity"] == "critical"
    assert "AKIAIOSFODNN7EXAMPLE" not in findings[0]["excerpt"]
    assert findings[0]["excerpt"].startswith("AKIA")


def test_scan_secrets_finds_password_assignment():
    findings = scan_secrets("db_password: hunter2")
    assert any(f["kind"] == "password-assignment" for f in findings)


def test_scan_secrets_clean_text_has_no_findings():
    assert scan_secrets("export APP_ENV=production\nrun tests") == []


def test_scan_secrets_empty_text():
    assert scan_secrets("") == []


# --- dependency checks ---

def test_check_dependencies_flags_known_vuln():
    findings = check_dependencies({"urllib3": "1.26.5", "pytest": "8.0.0"})
    assert len(findings) == 1
    assert findings[0]["package"] == "urllib3"
    assert findings[0]["severity"] == "critical"
    assert findings[0]["advisory"] == "CVE-2023-43804"


def test_check_dependencies_clean_pins():
    assert check_dependencies({"pytest": "8.0.0", "requests": "2.32.0"}) == []


def test_check_dependencies_custom_advisory_table():
    table = {"demo-lib": {"0.1.0": ("medium", "ADV-1")}}
    findings = check_dependencies({"demo-lib": "0.1.0"}, advisories=table)
    assert findings[0]["advisory"] == "ADV-1"


# --- pipeline templates ---

def test_check_template_passes_complete_pipeline():
    g = _graph_with_kinds(["lint", "test", "scan", "package"])
    assert check_template(g, "python-service") == []


def test_check_template_missing_scan_stage():
    g = _graph_with_kinds(["lint", "test", "package"])
    violations = check_template(g, "python-service")
    missing = [v for v in violations if "security-scan" in v["message"]]
    assert len(missing) == 1
    assert missing[0]["severity"] == "high"


def test_check_template_unknown_template():
    g = _graph_with_kinds(["lint"])
    violations = check_template(g, "no-such-template")
    assert len(violations) == 1
    assert "unknown template" in violations[0]["message"]


# --- capability registry ---

def test_registry_allows_caller_with_all_scopes():
    reg = CapabilityRegistry()
    reg.register(Capability("deploy", ["deploy:prod", "read:logs"], "platform"))
    assert reg.authorize(["deploy:prod", "read:logs"], "deploy") is True


def test_registry_denies_missing_scope():
    reg = CapabilityRegistry()
    reg.register(Capability("deploy", ["deploy:prod", "read:logs"], "platform"))
    assert reg.authorize(["read:logs"], "deploy") is False


def test_registry_denies_unknown_capability():
    reg = CapabilityRegistry()
    assert reg.authorize(["anything"], "nope") is False


def test_registry_usage_counts():
    reg = CapabilityRegistry()
    reg.register(Capability("deploy", ["deploy:prod"], "platform"))
    reg.authorize(["deploy:prod"], "deploy")
    reg.authorize([], "deploy")
    assert reg.usage_summary()["deploy"] == {"allowed": 1, "denied": 1}


def test_registry_duplicate_registration_raises():
    reg = CapabilityRegistry()
    reg.register(Capability("deploy", ["deploy:prod"], "platform"))
    with pytest.raises(ValueError):
        reg.register(Capability("deploy", ["deploy:prod"], "platform"))


# --- security gates ---

def test_gates_allow_clean_build():
    result = evaluate_gates([], [], [], [])
    assert result["deploy_allowed"] is True
    assert all(g["verdict"] == "passed" for g in result["gates"])


def test_gates_block_on_secret():
    result = evaluate_gates(
        [{"type": "secret", "severity": "critical"}], [], [], [])
    assert result["deploy_allowed"] is False
    assert result["gates"][0]["verdict"] == "blocked"


def test_gates_block_on_critical_vuln_warn_on_high():
    blocked = evaluate_gates(
        [], [{"severity": "critical"}], [], [])
    assert blocked["deploy_allowed"] is False
    warned = evaluate_gates(
        [], [{"severity": "high"}], [], [])
    assert warned["deploy_allowed"] is True
    assert warned["gates"][1]["verdict"] == "warning"


def test_gates_block_on_failed_step_and_policy():
    result = evaluate_gates(
        [], [], [{"type": "policy", "severity": "high", "message": "x"}],
        ["unit-shard-2"])
    assert result["deploy_allowed"] is False
    assert result["gates"][2]["verdict"] == "blocked"
    assert result["gates"][3]["verdict"] == "blocked"
