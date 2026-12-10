"""Tests for ops/cloud_app_modules.py (HPE Cloud Software Developer update)."""
from ops.cloud_app_modules import (
    CloudModule, build_test_plan, debug_issue, deploy, module_report,
    run_test_plan, validate_module,
)


def good(**kw):
    base = dict(name="edge-telemetry-api", runtime="python", image_tag="1.4.2",
                cpu_millicores=500, memory_mb=512,
                secret_refs=("vault://edge/api-key",), features=("ingest", "query"))
    base.update(kw)
    return CloudModule(**base)


def test_valid_module_is_policy_clean():
    assert validate_module(good()) == []


def test_latest_tag_rejected():
    assert any("pinned semver" in v for v in validate_module(good(image_tag="latest")))


def test_public_ingress_without_auth_rejected():
    v = validate_module(good(public_ingress=True, auth_required=False))
    assert any("authentication" in x for x in v)


def test_plaintext_secret_rejected():
    v = validate_module(good(secret_refs=("hunter2",)))
    assert any("vault://" in x for x in v)


def test_resource_caps_enforced():
    assert validate_module(good(cpu_millicores=9000))
    assert validate_module(good(memory_mb=64))


def test_unknown_runtime_rejected():
    assert validate_module(good(runtime="cobol"))


def test_test_plan_covers_features_and_auth():
    ids = [c["id"] for c in build_test_plan(good())]
    assert "edge-telemetry-api-ingest" in ids
    assert "edge-telemetry-api-auth" in ids
    assert "edge-telemetry-api-health" in ids


def test_run_test_plan_passes_and_marks_tested():
    m = good()
    r = run_test_plan(m)
    assert r["passed"] == r["total"] and m.state == "tested"


def test_failing_case_blocks_tested_state():
    m = good()
    r = run_test_plan(m, failing=("edge-telemetry-api-ingest",))
    assert r["failed"] == ["edge-telemetry-api-ingest"] and m.state == "registered"


def test_deploy_requires_tested_state():
    assert deploy(good())["deployed"] is False
    m = good(); run_test_plan(m)
    assert deploy(m)["deployed"] is True and m.state == "deployed"


def test_debug_rollback_over_threshold():
    m = good(); run_test_plan(m); deploy(m)
    assert debug_issue(m, 0.09)["action"] == "rollback" and m.state == "rolled_back"


def test_debug_healthy_and_watch_and_report():
    m = good(); run_test_plan(m); deploy(m)
    assert debug_issue(m, 0.01)["action"] == "none"
    assert debug_issue(m, 0.04)["action"] == "watch"
    rep = module_report([m, good(name="bad-one", image_tag="latest")])
    assert rep["total"] == 2 and rep["policy_clean"] == 1
    assert rep["by_state"]["deployed"] == 1
