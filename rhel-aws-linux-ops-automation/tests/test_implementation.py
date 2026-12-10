import pytest

from rhel_ops.implementation import (
    Environment,
    ImplementationChecklist,
    readiness_report,
    render_runbook,
)


def good_env(**overrides):
    base = dict(
        client="Acme Capital",
        hostname="trade01.acme.example.com",
        java_version=17,
        app_port=8443,
        env_vars={
            "JAVA_HOME": "/usr/lib/jvm/java-17",
            "APP_HOME": "/opt/platform",
            "LOG_DIR": "/var/log/platform",
            "CONFIG_DIR": "/etc/platform",
        },
        directories=("/var/log/platform", "/etc/platform"),
        git_branch="release/2026.12",
    )
    base.update(overrides)
    return Environment(**base)


def test_valid_environment_has_no_problems():
    assert good_env().validate() == []
    assert good_env().is_valid


def test_unsupported_java_flagged():
    problems = good_env(java_version=8).validate()
    assert any("Java 8 unsupported" in p for p in problems)


def test_bad_hostname_and_port_flagged():
    problems = good_env(hostname="not a host", app_port=80).validate()
    assert any("FQDN" in p for p in problems)
    assert any("app_port 80" in p for p in problems)


def test_missing_env_var_flagged():
    env = good_env()
    del env.env_vars["LOG_DIR"]
    assert "missing required env var LOG_DIR" in env.validate()


def test_relative_directory_flagged():
    problems = good_env(directories=("relative/path",)).validate()
    assert any("not an absolute path" in p for p in problems)


def test_stages_complete_in_order():
    checklist = ImplementationChecklist(good_env())
    for stage in ("provision", "configure", "integrate", "test", "sign_off"):
        checklist.complete(stage)
    assert checklist.next_stage == "go_live"
    assert checklist.ready_for_go_live
    assert checklist.progress_pct == 83


def test_out_of_order_stage_rejected():
    checklist = ImplementationChecklist(good_env())
    with pytest.raises(ValueError, match="next stage is 'provision'"):
        checklist.complete("test")


def test_configure_blocked_by_invalid_environment():
    checklist = ImplementationChecklist(good_env(java_version=8))
    checklist.complete("provision")
    with pytest.raises(ValueError, match="environment invalid"):
        checklist.complete("configure")


def test_block_and_unblock_stage():
    checklist = ImplementationChecklist(good_env())
    checklist.block("provision", "host not delivered")
    with pytest.raises(ValueError, match="blocked"):
        checklist.complete("provision")
    checklist.unblock("provision")
    checklist.complete("provision")
    assert checklist.completed == ["provision"]


def test_runbook_is_deterministic_bash():
    script = render_runbook(good_env())
    assert script.startswith("#!/usr/bin/env bash\nset -euo pipefail\n")
    assert 'export JAVA_HOME="/usr/lib/jvm/java-17"' in script
    assert "git -C \"$APP_HOME\" checkout release/2026.12" in script
    assert 'mkdir -p "/var/log/platform"' in script
    assert script == render_runbook(good_env())


def test_readiness_report_no_go_then_go():
    checklist = ImplementationChecklist(good_env())
    report = readiness_report(checklist)
    assert report["verdict"] == "NO-GO"
    assert report["config_valid"] is True
    for stage in ("provision", "configure", "integrate", "test", "sign_off"):
        checklist.complete(stage)
    report = readiness_report(checklist)
    assert report["verdict"] == "GO"
    assert report["ready_for_go_live"] is True


def test_readiness_report_lists_config_problems():
    checklist = ImplementationChecklist(good_env(app_port=70000))
    report = readiness_report(checklist)
    assert report["config_valid"] is False
    assert report["verdict"] == "NO-GO"
    assert any("app_port" in p for p in report["config_problems"])
