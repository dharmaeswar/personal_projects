"""End-to-end demo: scaffold -> validate -> bundle -> local dev -> test -> CI.

Runs entirely locally with mocked bindings; no cloud account, no network.
"""

import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from workbench import (LocalDevServer, bundle, generate_ci, run_test_suite,
                       validate_config)
from workbench.frameworks import FetchAdapter, Response
from workbench.scaffold import scaffold


def main() -> int:
    with tempfile.TemporaryDirectory() as tmp:
        target = os.path.join(tmp, "demo-worker")
        written, errors = scaffold("demo-worker", "hono", target)
        assert not errors, errors
        print(f"scaffolded: {len(written)} files")

        raw = {
            "name": "demo-worker",
            "main": "src/index.js",
            "compatibility_date": "2026-11-30",
            "routes": [{"pattern": "/health"}, {"pattern": "/users/:id"}],
            "kv_namespaces": [{"binding": "CACHE"}],
            "queues": [{"binding": "TASKS"}],
        }
        config, errors = validate_config(raw)
        assert not errors, errors
        print(f"config valid: {config.name}, {len(config.routes)} routes, "
              f"{len(config.kv_namespaces)} KV binding(s)")

        here = os.path.dirname(os.path.abspath(__file__))
        modules = {}
        for name in ("index.js", "greet.js"):
            with open(os.path.join(here, "examples", name)) as fh:
                modules[f"src/{name}"] = fh.read()
        result, errors = bundle("src/index.js", modules)
        assert not errors, errors
        print(f"bundle ok: {result.modules} ({result.size_bytes} bytes)")

        def handler(request):
            if request.path == "/health":
                return Response(status=200, body="ok")
            return Response(status=404, body="not found")

        server = LocalDevServer(FetchAdapter(handler))
        suite = run_test_suite(server, [
            {"name": "health ok", "method": "GET", "path": "/health",
             "expect_status": 200, "expect_body": "ok"},
            {"name": "unknown 404", "method": "GET", "path": "/nope",
             "expect_status": 404},
        ])
        print(f"tests: {suite['passed']}/{suite['total']} passed")
        print(server.metrics.dashboard())

        text, errors = generate_ci("worker.toml",
                                   ["install", "build", "test", "deploy"])
        assert not errors, errors
        print("--- CI workflow (first lines) ---")
        print("\n".join(text.splitlines()[:12]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
