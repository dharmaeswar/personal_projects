"""Local dev server, test harness, and CI generation for worker projects."""

from __future__ import annotations

import json
import time

from .bindings import Bindings
from .frameworks import Request, Response
from .metrics import Metrics


class LocalDevServer:
    """Dispatch requests to a handler with mocked bindings, recording metrics.

    The first request to a route is a cold start (the worker process boots);
    later requests on the same route are warm. A handler exception becomes a
    500 response and an error in the metrics — the server never crashes.
    """

    def __init__(self, adapter, bindings: Bindings | None = None):
        self.adapter = adapter
        self.bindings = bindings or Bindings()
        self.metrics = Metrics()
        self._warm_routes: set[str] = set()

    def dispatch(self, method: str, path: str, body: str = "") -> Response:
        cold = path not in self._warm_routes
        start = time.monotonic()
        try:
            response = self.adapter.handle(Request(method=method, path=path, body=body))
        except Exception as exc:  # noqa: BLE001 - local dev must not crash
            response = Response(status=500, body=f"handler error: {exc}")
        duration_ms = round((time.monotonic() - start) * 1000, 3)
        self._warm_routes.add(path)
        self.metrics.record(duration_ms, response.status,
                            cold_start=cold, route=path)
        return response


def run_test_case(server: LocalDevServer, case: dict) -> dict:
    """Run one test case against the dev server and compare expectations."""
    response = server.dispatch(case.get("method", "GET"), case["path"],
                               case.get("body", ""))
    problems: list[str] = []
    if "expect_status" in case and response.status != case["expect_status"]:
        problems.append(
            f"status: expected {case['expect_status']}, got {response.status}")
    if "expect_body" in case and response.body != case["expect_body"]:
        problems.append(
            f"body: expected {case['expect_body']!r}, got {response.body!r}")
    if "expect_json" in case:
        try:
            actual = json.loads(response.body)
        except (json.JSONDecodeError, TypeError):
            problems.append(f"body is not JSON: {response.body!r}")
            actual = None
        if actual is not None and actual != case["expect_json"]:
            problems.append(
                f"json: expected {case['expect_json']!r}, got {actual!r}")
    return {"name": case.get("name", case["path"]), "passed": not problems,
            "problems": problems, "status": response.status}


def run_test_suite(server: LocalDevServer, cases: list[dict]) -> dict:
    """Run a list of cases; returns counts plus per-case results."""
    results = [run_test_case(server, c) for c in cases]
    passed = sum(1 for r in results if r["passed"])
    return {"total": len(results), "passed": passed,
            "failed": len(results) - passed, "results": results}


KNOWN_STAGES = ("install", "build", "test", "deploy")


def generate_ci(config_name: str, stages: list[str],
                node_version: str = "20") -> tuple[str | None, list[str]]:
    """Generate a GitHub Actions workflow for build/test/deploy.

    Returns (yaml_text, errors). Unknown stage names are errors; the deploy
    step is a placeholder that names the deploy command instead of running
    one, so generating CI never deploys anything.
    """
    errors = [f"unknown CI stage {s!r}" for s in stages if s not in KNOWN_STAGES]
    if errors:
        return None, errors
    steps: list[str] = [
        "name: worker-ci",
        "",
        "on: [push, pull_request]",
        "",
        "jobs:",
        "  worker:",
        "    runs-on: ubuntu-latest",
        "    steps:",
        "      - uses: actions/checkout@v4",
        f"      - uses: actions/setup-node@v4\n        with:\n          node-version: '{node_version}'",
    ]
    if "install" in stages:
        steps.append("      - name: Install dependencies\n        run: npm ci")
    if "build" in stages:
        steps.append(
            "      - name: Bundle worker\n"
            f"        run: python -m workbench.cli bundle --config {config_name}")
    if "test" in stages:
        steps.append(
            "      - name: Run worker tests\n"
            f"        run: python -m workbench.cli test --config {config_name}")
    if "deploy" in stages:
        steps.append(
            "      - name: Deploy worker (manual approval required)\n"
            "        if: github.ref == 'refs/heads/main'\n"
            f"        run: echo 'deploy {config_name} (placeholder — wire up wrangler deploy)'")
    return "\n".join(steps) + "\n", []
