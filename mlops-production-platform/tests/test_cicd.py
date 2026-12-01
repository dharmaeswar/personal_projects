from mlops.cicd import MLPipeline, Stage, validate_workflow


def _ok(name):
    return Stage(name, {"check": lambda: (True, "ok")})


def test_pipeline_deploys_when_all_stages_pass():
    pipeline = MLPipeline([_ok("test"), _ok("build"), _ok("deploy")],
                          deploy_version="v2", previous_version="v1")
    result = pipeline.run()
    assert result["deployed"] is True
    assert pipeline.deployed_version == "v2"


def test_pipeline_stops_at_first_failure():
    failing = Stage("scan", {"cve-scan": lambda: (False, "critical CVE-2026-1")})
    pipeline = MLPipeline([_ok("test"), failing, _ok("deploy")],
                          deploy_version="v2")
    result = pipeline.run()
    assert result["deployed"] is False
    assert result["stopped_at"] == "scan"
    assert "CVE-2026-1" in result["reason"]
    assert pipeline.deployed_version is None


def test_rollback_restores_previous_version():
    pipeline = MLPipeline([_ok("test")], deploy_version="v2",
                          previous_version="v1")
    pipeline.run()
    assert pipeline.rollback() == "v1"


def test_workflow_validation_accepts_complete_workflow():
    text = """
jobs:
  test:
    steps:
      - run: python3 -m pytest -q
  build:
    steps:
      - run: docker build -t app .
  scan:
    steps:
      - run: echo scan
  deploy:
    steps:
      - run: kubectl apply -f k8s/
      - name: rollback
        if: failure()
        run: kubectl rollout undo deployment/app
"""
    assert validate_workflow(text)["valid"] is True


def test_workflow_validation_flags_missing_jobs():
    result = validate_workflow("jobs:\n  test:\n    steps:\n      - run: pytest\n")
    assert result["valid"] is False
    assert any("missing jobs" in p for p in result["problems"])
