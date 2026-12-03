from ci_orchestrator.cache import BuildCache
from ci_orchestrator.graph import BuildGraph, BuildStep
from ci_orchestrator.runner import run_build


def _graph():
    g = BuildGraph()
    g.add(BuildStep("compile", "make", duration_s=100, kind="build"))
    g.add(BuildStep("unit", "pytest", deps=["compile"], duration_s=60, kind="test"))
    g.add(BuildStep("package", "docker build", deps=["unit"], duration_s=30,
                    kind="package", cacheable=False))
    return g


def test_runner_all_pass_makespan():
    report = run_build(_graph(), workers=2)
    assert report["passed"] == 3
    assert report["failed"] == []
    assert report["scheduled_makespan_s"] == 190


def test_runner_flaky_retry_passes_and_is_flagged():
    report = run_build(_graph(), outcomes={"unit": [False, True]}, workers=2)
    assert report["passed"] == 3
    assert report["flaky_steps"] == ["unit"]
    unit = [s for s in report["steps"] if s["step"] == "unit"][0]
    assert unit["retries"] == 1
    assert unit["status"] == "passed"


def test_runner_cached_step_skips_work():
    cache = BuildCache()
    files = {"compile": "src v1\n", "unit": "tests v1\n", "package": "Dockerfile\n"}
    first = run_build(_graph(), files=files, cache=cache, workers=2)
    assert first["cache_hits"] == 0
    second = run_build(_graph(), files=files, cache=cache, workers=2)
    assert second["cached_steps"] == ["compile", "unit"]
    assert second["cache_hits"] == 2
    compile_step = [s for s in second["steps"] if s["step"] == "compile"][0]
    assert compile_step["duration_s"] == 0.0


def test_runner_failed_step_is_triaged():
    report = run_build(
        _graph(),
        outcomes={"unit": [False, False]},
        failure_logs={"unit": "AssertionError: expected 5, got 3"},
        workers=2,
    )
    assert report["failed"] == ["unit"]
    unit = [s for s in report["steps"] if s["step"] == "unit"][0]
    assert unit["triage"]["category"] == "test"


def test_runner_metrics_match_steps():
    report = run_build(_graph(), workers=2)
    assert report["metrics"]["steps"] == 3
    assert report["metrics"]["pass_rate"] == 1.0
    assert "ci_steps_total 3" in report["prometheus"]
