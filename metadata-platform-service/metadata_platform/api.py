"""REST API over the metadata platform service (Python standard library).

A thin HTTP boundary so other services can use the platform without
importing it: health, search, lineage walks, knowledge-graph neighbours,
and metadata applies. Routing is a pure function (`dispatch`) so the
whole API is testable without opening a socket; `serve` is only the
`http.server` wrapper around it.

Honest limit: this is a demo API on `http.server`, not a production
service — no auth, no TLS, no rate limiting, and the store is the
in-memory service, so nothing persists past the process.
"""
from __future__ import annotations

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse


def _node_view(entry):
    node_id, relation, depth = entry
    return {"node_id": node_id, "relation": relation, "depth": depth}


def dispatch(service, method, path, body=None):
    """Route one request. Returns (status_code, payload_dict)."""
    parsed = urlparse(path)
    parts = [p for p in parsed.path.split("/") if p]
    query = {k: v[0] for k, v in parse_qs(parsed.query).items()}

    if method == "GET" and parts == ["health"]:
        return 200, service.health()

    if method == "GET" and parts == ["search"]:
        results = service.search(
            query.get("q", ""),
            template=query.get("template"),
            owner=query.get("owner"),
        )
        return 200, {"results": results}

    if method == "GET" and len(parts) == 3 and parts[0] == "lineage":
        node_id, direction = parts[1], parts[2]
        try:
            if direction == "upstream":
                walk = service.lineage.upstream(node_id)
            elif direction == "downstream":
                walk = service.lineage.downstream(node_id)
            else:
                return 404, {"error": f"unknown lineage direction {direction!r}"}
        except KeyError:
            return 404, {"error": f"unknown node {node_id!r}"}
        return 200, {"node_id": node_id, "direction": direction,
                     "nodes": [_node_view(e) for e in walk]}

    if method == "GET" and len(parts) == 3 and parts[0] == "graph" and parts[2] == "neighbors":
        from .knowledge_graph import KnowledgeGraph

        try:
            neighbours = KnowledgeGraph(service.lineage).neighbors(parts[1])
        except KeyError:
            return 404, {"error": f"unknown node {parts[1]!r}"}
        return 200, {"node_id": parts[1],
                     "neighbors": [{"node_id": n, "direction": d, "relation": r}
                                   for n, d, r in neighbours]}

    if method == "POST" and parts == ["metadata"]:
        if not isinstance(body, dict):
            return 400, {"error": "JSON object body required"}
        for field in ("object_id", "template_name", "values"):
            if field not in body:
                return 400, {"error": f"missing field {field!r}"}
        try:
            instance = service.apply_metadata(
                body["object_id"], body["template_name"], body["values"],
                owner=body.get("owner", ""),
            )
        except (KeyError, ValueError) as exc:
            return 400, {"error": str(exc)}
        return 201, {"object_id": instance.object_id,
                     "template_name": instance.template_name,
                     "version": instance.version,
                     "values": dict(instance.values)}

    return 404, {"error": f"no route for {method} {parsed.path}"}


def make_handler(service):
    class Handler(BaseHTTPRequestHandler):
        def _send(self, status, payload):
            data = json.dumps(payload).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            self._send(*dispatch(service, "GET", self.path))

        def do_POST(self):
            length = int(self.headers.get("Content-Length") or 0)
            raw = self.rfile.read(length) if length else b""
            try:
                body = json.loads(raw.decode("utf-8")) if raw else None
            except (ValueError, UnicodeDecodeError):
                self._send(400, {"error": "invalid JSON body"})
                return
            self._send(*dispatch(service, "POST", self.path, body))

        def log_message(self, *args):
            pass

    return Handler


def serve(service, host="127.0.0.1", port=8000):
    """Serve the API until interrupted. Demo use only (see module docstring)."""
    server = ThreadingHTTPServer((host, port), make_handler(service))
    print(f"metadata platform API on http://{host}:{port}")
    server.serve_forever()
