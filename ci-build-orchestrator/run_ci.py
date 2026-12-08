"""Demo run: a monorepo CI build through the orchestrator.

Seeded, deterministic, synthetic data only. The build has a lint step,
two compile steps, three sharded unit-test steps, an integration step
and a package step. One test shard is flaky (fails, passes on retry);
one compile step is unchanged since the last run, so the cache skips it.
"""
import json

from ci_orchestrator.cache import BuildCache, content_hash
from ci_orchestrator.devsecops import (
    Capability,
    CapabilityRegistry,
    check_dependencies,
    check_template,
    evaluate_gates,
    scan_secrets,
)
from ci_orchestrator.graph import BuildGraph, BuildStep
from ci_orchestrator.runner import run_build

FILES = {
    "lint": "ruff==0.4.0\n",
    "compile-api": "api/server.py v12\n",
    "compile-web": "web/app.js v7\n",  # unchanged since last run -> cache hit
    "unit-shard-1": "tests/test_a.py v3\n",
    "unit-shard-2": "tests/test_b.py v3\n",
    "unit-shard-3": "tests/test_c.py v3\n",
    "integration": "tests/test_e2e.py v2\n",
    "security-scan": "deps.txt v2\n",
    "package": "Dockerfile v5\n",
}

# Seeded config text for the security scan: one planted example key
# (the documented AWS example value, not a real credential).
CONFIG_TEXT = "aws_access_key_id = AKIAIOSFODNN7EXAMPLE\nregion = us-east-1\n"

# Seeded pinned dependencies: one known-vulnerable pin.
DEPS = {"requests": "2.32.0", "urllib3": "1.26.5", "pytest": "8.0.0"}

OUTCOMES = {
    "lint": [True],
    "compile-api": [True],
    "compile-web": [True],
    "unit-shard-1": [True],
    "unit-shard-2": [False, True],  # flaky: fails, passes on retry
    "unit-shard-3": [True],
    "integration": [True],
    "security-scan": [True],
    "package": [True],
}


def demo_graph():
    g = BuildGraph()
    g.add(BuildStep("lint", "ruff check .", duration_s=45, kind="lint", priority=2))
    g.add(BuildStep("compile-api", "javac api", duration_s=180, kind="build", priority=2))
    g.add(BuildStep("compile-web", "npm run build", duration_s=150, kind="build", priority=2))
    for i in (1, 2, 3):
        g.add(BuildStep(f"unit-shard-{i}", f"pytest -k shard{i}",
                        deps=["compile-api", "compile-web"],
                        duration_s=120, kind="test", priority=1))
    g.add(BuildStep("integration", "pytest tests/test_e2e.py",
                    deps=["unit-shard-1", "unit-shard-2", "unit-shard-3"],
                    duration_s=240, kind="test", priority=1))
    g.add(BuildStep("security-scan", "scan-secrets && check-deps",
                    deps=["integration"], duration_s=60, kind="scan",
                    priority=1, cacheable=False))
    g.add(BuildStep("package", "docker build .",
                    deps=["security-scan"], duration_s=90, kind="package",
                    priority=0, cacheable=False))
    return g


def devsecops_demo(graph, report):
    """Run the DevSecOps layer over the demo build and print the verdicts."""
    secrets = scan_secrets(CONFIG_TEXT)
    vulns = check_dependencies(DEPS)
    violations = check_template(graph, "python-service")
    gates = evaluate_gates(secrets, vulns, violations, report["failed"])
    registry = CapabilityRegistry()
    registry.register(Capability("deploy", ["deploy:prod", "read:logs"], "platform"))
    deployer_ok = registry.authorize(["deploy:prod", "read:logs"], "deploy")
    viewer_ok = registry.authorize(["read:logs"], "deploy")
    print("DevSecOps gates:")
    for gate in gates["gates"]:
        print(f"  {gate['gate']}: {gate['verdict']} — {gate['detail']}")
    print(f"  deploy allowed: {gates['deploy_allowed']}")
    print(f"Capability registry: deployer authorized={deployer_ok}, "
          f"viewer authorized={viewer_ok}, usage={registry.usage_summary()}")
    return {
        "secrets": secrets,
        "vulnerabilities": vulns,
        "template_violations": violations,
        "gates": gates,
        "capability_usage": registry.usage_summary(),
    }


def main():
    cache = BuildCache()
    # Seed the cache as if compile-web ran unchanged in the previous build.
    cache.put(content_hash({"compile-web": FILES["compile-web"]}),
              {"step": "compile-web", "status": "ok"})
    report = run_build(demo_graph(), outcomes=OUTCOMES, files=FILES,
                       cache=cache, workers=3, max_retries=1)
    report["devsecops"] = devsecops_demo(demo_graph(), report)
    with open("build_report.json", "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2)
    m = report["metrics"]
    print(f"Steps: {len(report['steps'])}  Passed: {report['passed']}  "
          f"Failed: {len(report['failed'])}")
    print(f"Scheduled makespan: {report['scheduled_makespan_s']:.0f}s  "
          f"Total step time: {report['total_step_time_s']:.0f}s")
    print(f"Cached steps: {report['cached_steps']}  "
          f"(hits {report['cache_hits']}, misses {report['cache_misses']})")
    print(f"Flaky steps (failed then passed on retry): {report['flaky_steps']}")
    print(f"Pass rate: {m['pass_rate']:.0%}  Mean duration: {m['mean_duration_s']:.1f}s  "
          f"p95 duration: {m['p95_duration_s']:.0f}s  "
          f"Mean queue wait: {m['mean_queue_wait_s']:.1f}s")
    print("Report written to build_report.json")


if __name__ == "__main__":
    main()
