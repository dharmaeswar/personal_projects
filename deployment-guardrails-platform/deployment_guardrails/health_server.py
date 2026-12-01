"""Tiny health endpoint for the guardrails platform service.

Stdlib-only HTTP server. It answers two endpoints so a container
orchestrator (or a load balancer) can probe the service the way the
platform's own guardrails require of every service it checks:

- ``/health`` -- 200 with a JSON summary of the fleet evaluation
  (services checked, deployable, blocked, guardrail violations).
- ``/ready`` -- 200 when the service registry loads cleanly from
  ``services.json``; 503 otherwise.

The evaluation is read-only: it never writes to the audit log, so
probing the endpoint does not change any recorded decision.

Usage:  python -m deployment_guardrails.health_server [--port 8080]
"""

from __future__ import annotations

import argparse
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from deployment_guardrails.fleet import FleetDashboard, FleetService
from deployment_guardrails.policies import evaluate_template
from deployment_guardrails.templates import DeploymentTemplate, Registry

ROOT = Path(__file__).resolve().parent.parent


def evaluate_fleet(config_path: Path = ROOT / "services.json") -> dict:
    """Evaluate every template in the config and return a summary dict."""
    config = json.loads(config_path.read_text())
    registry = Registry()
    registry.register_many(
        DeploymentTemplate.from_dict(s) for s in config["services"]
    )
    dashboard = FleetDashboard()
    total_violations = 0
    for raw in config["services"]:
        template = registry.get(raw["service"])
        decision = evaluate_template(template)
        total_violations += len(decision.violations)
        dashboard.add(
            FleetService(
                service=raw["service"],
                version=raw["version"],
                slo_target=raw["slo_target"],
                availability=raw["availability"],
                error_budget_remaining_pct=raw["error_budget_remaining_pct"],
                open_incidents=raw["open_incidents"],
                decision=decision,
            )
        )
    return {
        "status": "ok",
        "services_checked": dashboard.service_count,
        "deployable": dashboard.deployable_count,
        "blocked": dashboard.blocked_count,
        "guardrail_violations": total_violations,
        "average_safety_score": dashboard.average_safety_score,
    }


def registry_loads(config_path: Path = ROOT / "services.json") -> bool:
    """True when the service registry loads from the config file."""
    try:
        config = json.loads(config_path.read_text())
        registry = Registry()
        registry.register_many(
            DeploymentTemplate.from_dict(s) for s in config["services"]
        )
        return len(config["services"]) > 0
    except Exception:
        return False


class HealthHandler(BaseHTTPRequestHandler):
    """Serve /health and /ready; everything else is a 404."""

    def _send_json(self, status: int, payload: dict) -> None:
        body = json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:  # noqa: N802 - http.server naming
        if self.path == "/health":
            self._send_json(200, evaluate_fleet())
        elif self.path == "/ready":
            if registry_loads():
                self._send_json(200, {"status": "ready"})
            else:
                self._send_json(503, {"status": "not-ready"})
        else:
            self._send_json(404, {"status": "not-found"})

    def log_message(self, *args) -> None:  # keep probe traffic quiet
        pass


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8080)
    args = parser.parse_args()
    server = ThreadingHTTPServer(("0.0.0.0", args.port), HealthHandler)
    print(f"guardrails health server listening on :{args.port} (/health, /ready)")
    server.serve_forever()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
