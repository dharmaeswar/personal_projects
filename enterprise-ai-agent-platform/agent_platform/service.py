"""HTTP service: the platform's API surface (stdlib http.server).

Endpoints:
  POST /agents            create an agent (draft)
  GET  /agents            list agents for a tenant (?tenant=...)
  POST /agents/{id}/deploy  deploy a tested agent
  POST /agents/{id}/ask    run the multi-agent orchestrator for a question
  GET  /runs/{id}         load a persisted run from the store
  GET  /health            liveness check

Auth is a bearer token compared against an environment-provided value in
production; the demo accepts the fixed token "demo-token" so the service
can be exercised offline. Never run the demo token in production.
"""
from __future__ import annotations

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from .memory import Memory
from .orchestrator import Orchestrator
from .registry import AgentRegistry
from .retrieval import RetrievalIndex
from .store import RunStore
from .tools import DOCUMENTS, ToolRegistry

DEMO_TOKEN = "demo-token"


def build_platform() -> dict:
    tools = ToolRegistry()
    tools.register_defaults()
    index = RetrievalIndex(list(DOCUMENTS))
    memory = Memory()
    registry = AgentRegistry()
    store = RunStore()
    orchestrator = Orchestrator(tools, index, memory,
                                ["docs:read", "holdings:read", "limits:read"])
    return {"tools": tools, "index": index, "memory": memory,
            "registry": registry, "store": store, "orchestrator": orchestrator}


def make_handler(platform: dict):
    registry: AgentRegistry = platform["registry"]
    orchestrator: Orchestrator = platform["orchestrator"]
    store: RunStore = platform["store"]

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):  # keep test output clean
            pass

        def _send(self, status: int, payload: dict) -> None:
            body = json.dumps(payload).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _auth(self) -> bool:
            return self.headers.get("Authorization") == f"Bearer {DEMO_TOKEN}"

        def _read_json(self) -> dict:
            length = int(self.headers.get("Content-Length") or 0)
            if not length:
                return {}
            return json.loads(self.rfile.read(length) or b"{}")

        def do_GET(self):  # noqa: N802
            parsed = urlparse(self.path)
            if parsed.path == "/health":
                return self._send(200, {"status": "ok"})
            if parsed.path == "/agents":
                tenant = parse_qs(parsed.query).get("tenant", [""])[0]
                agents = registry.list_by_tenant(tenant)
                return self._send(200, {"agents": [
                    {"agent_id": a.agent_id, "name": a.name, "status": a.status}
                    for a in agents]})
            if parsed.path.startswith("/runs/"):
                run = store.load_run(parsed.path.split("/runs/")[1])
                if run is None:
                    return self._send(404, {"error": "run not found"})
                return self._send(200, run)
            return self._send(404, {"error": "not found"})

        def do_POST(self):  # noqa: N802
            if not self._auth():
                return self._send(401, {"error": "unauthorized"})
            parsed = urlparse(self.path)
            body = self._read_json()
            if parsed.path == "/agents":
                try:
                    agent = registry.create(
                        body["agent_id"], body["name"], body.get("owner", ""),
                        body.get("tenant", ""), body["system_prompt"],
                        body.get("tool_names", []))
                except Exception as exc:  # noqa: BLE001
                    return self._send(400, {"error": str(exc)})
                return self._send(201, {"agent_id": agent.agent_id,
                                        "status": agent.status})
            parts = parsed.path.strip("/").split("/")
            if len(parts) == 3 and parts[0] == "agents" and parts[2] == "deploy":
                try:
                    agent = registry.mark_tested(parts[1])
                    registry.deploy(parts[1])
                except Exception as exc:  # noqa: BLE001
                    return self._send(400, {"error": str(exc)})
                return self._send(200, {"agent_id": agent.agent_id,
                                        "status": agent.status})
            if len(parts) == 3 and parts[0] == "agents" and parts[2] == "ask":
                try:
                    agent = registry.get(parts[1])
                except Exception as exc:  # noqa: BLE001
                    return self._send(404, {"error": str(exc)})
                if agent.status != "deployed":
                    return self._send(409, {"error": f"agent status is {agent.status}"})
                run = orchestrator.execute(agent.agent_id, agent.tenant,
                                           body.get("question", ""))
                store.save_run(run.run_id, run.kind, run.target_id,
                               run.tenant, run.status, run.answer)
                return self._send(200, {"run_id": run.run_id, "status": run.status,
                                        "answer": run.answer})
            return self._send(404, {"error": "not found"})

    return Handler


def serve(port: int = 8080) -> None:
    platform = build_platform()
    server = ThreadingHTTPServer(("127.0.0.1", port), make_handler(platform))
    print(f"Enterprise AI Agent Platform API on http://127.0.0.1:{port}")
    server.serve_forever()


if __name__ == "__main__":
    serve()
