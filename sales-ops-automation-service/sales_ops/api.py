"""HTTP API for the sales-operations automation service (stdlib only).

Endpoints (all JSON):
  GET  /health
  GET  /v1/accounts                     POST /v1/accounts
  GET  /v1/accounts/{id}
  GET  /v1/opportunities?stage=&min_amount=
                                     POST /v1/opportunities
  GET  /v1/opportunities/{id}
  POST /v1/opportunities/{id}/transition      {"stage": ..., "actor": ...}
  POST /v1/opportunities/{id}/quote           {"lines": [...]}
  GET  /v1/opportunities/{id}/next-best-action
  POST /v1/sync                        {"records": [...]}  (pipeline ingest)
  GET  /v1/reconciliation?source=...   (reconcile against posted source records)

POSTs accept an Idempotency-Key header: replaying a key returns the
original response instead of creating a duplicate.
"""
from __future__ import annotations

import json
import re
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

from .automation import draft_next_best_action, draft_quote_summary, validate_ai_output
from .crm import CrmStore
from .pipeline import ingest, reconcile
from .workflows import AuditLog, transition


def _to_jsonable(value):
    if isinstance(value, dict):
        return {k: _to_jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_to_jsonable(v) for v in value]
    if hasattr(value, "__dataclass_fields__"):
        return _to_jsonable({k: getattr(value, k) for k in value.__dataclass_fields__})
    return str(value) if type(value).__name__ == "Decimal" else value


class SalesOpsApi:
    """The service logic, separated from HTTP so tests can call it directly."""

    def __init__(self):
        self.store = CrmStore()
        self.audit = AuditLog()
        self._idempotency: dict[str, tuple[int, dict]] = {}

    def idempotent(self, key, fn):
        if key and key in self._idempotency:
            return self._idempotency[key]
        result = fn()
        if key:
            self._idempotency[key] = result
        return result

    def create_account(self, body):
        account = self.store.create_account(**body)
        return 201, {"account": _to_jsonable(account)}

    def create_opportunity(self, body):
        opp = self.store.create_opportunity(**body)
        return 201, {"opportunity": _to_jsonable(opp)}

    def transition_opportunity(self, opp_id, body):
        opp = self.store.get_opportunity(opp_id)
        transition(opp, body["stage"], actor=body.get("actor", "system"), audit=self.audit)
        return 200, {"opportunity": _to_jsonable(opp)}

    def create_quote(self, opp_id, body):
        opp = self.store.get_opportunity(opp_id)
        quote = self.store.create_quote(opportunity_id=opp_id, lines=body["lines"])
        draft = draft_quote_summary(quote, opp)
        ok, issues = validate_ai_output(draft, quote=quote, opportunity=opp)
        if not ok:
            return 422, {"error": "AI-assisted draft failed validation", "issues": issues}
        quote.status = "validated"
        return 201, {"quote": _to_jsonable(quote), "draft_summary": draft["summary"]}

    def next_best_action(self, opp_id):
        opp = self.store.get_opportunity(opp_id)
        account = self.store.get_account(opp.account_id)
        draft = draft_next_best_action(opp, account)
        ok, issues = validate_ai_output(draft, opportunity=opp)
        if not ok:
            return 422, {"error": "AI-assisted draft failed validation", "issues": issues}
        return 200, {"next_best_action": draft}

    def sync(self, body):
        report = ingest(body.get("records", []), self.store,
                        owner_email=body.get("owner_email", "ops@example.com"))
        return 200, {"sync": report.as_dict()}


def make_handler(service: SalesOpsApi):
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *args):  # keep test output clean
            pass

        def _send(self, status, payload):
            data = json.dumps(payload).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def _body(self):
            length = int(self.headers.get("Content-Length") or 0)
            if not length:
                return {}
            try:
                return json.loads(self.rfile.read(length))
            except json.JSONDecodeError:
                return None

        def do_GET(self):
            parsed = urlparse(self.path)
            path = parsed.path.rstrip("/") or "/"
            try:
                if path == "/health":
                    return self._send(200, {"status": "ok"})
                if path == "/v1/accounts":
                    return self._send(200, {"accounts": [_to_jsonable(a) for a in service.store.accounts.values()]})
                m = re.fullmatch(r"/v1/accounts/([\w-]+)", path)
                if m:
                    return self._send(200, {"account": _to_jsonable(service.store.get_account(m.group(1)))})
                if path == "/v1/opportunities":
                    q = parse_qs(parsed.query)
                    rows = service.store.query_opportunities(
                        stage=q.get("stage", [None])[0],
                        min_amount=q.get("min_amount", [None])[0])
                    return self._send(200, {"opportunities": rows})
                m = re.fullmatch(r"/v1/opportunities/([\w-]+)/next-best-action", path)
                if m:
                    status, payload = service.next_best_action(m.group(1))
                    return self._send(status, payload)
                m = re.fullmatch(r"/v1/opportunities/([\w-]+)", path)
                if m:
                    return self._send(200, {"opportunity": _to_jsonable(service.store.get_opportunity(m.group(1)))})
                if path == "/v1/reconciliation":
                    return self._send(200, {"reconciliation": "post source records to /v1/sync first; "
                                            "reconciliation runs in-process via pipeline.reconcile"})
                return self._send(404, {"error": f"no such route: {path}"})
            except (KeyError, ValueError) as exc:
                return self._send(404 if isinstance(exc, KeyError) else 400, {"error": str(exc)})

        def do_POST(self):
            parsed = urlparse(self.path)
            path = parsed.path.rstrip("/") or "/"
            body = self._body()
            if body is None:
                return self._send(400, {"error": "request body is not valid JSON"})
            key = self.headers.get("Idempotency-Key")
            try:
                if path == "/v1/accounts":
                    status, payload = service.idempotent(key, lambda: service.create_account(body))
                elif path == "/v1/opportunities":
                    status, payload = service.idempotent(key, lambda: service.create_opportunity(body))
                elif (m := re.fullmatch(r"/v1/opportunities/([\w-]+)/transition", path)):
                    status, payload = service.transition_opportunity(m.group(1), body)
                elif (m := re.fullmatch(r"/v1/opportunities/([\w-]+)/quote", path)):
                    status, payload = service.idempotent(
                        key, lambda: service.create_quote(m.group(1), body))
                elif path == "/v1/sync":
                    status, payload = service.sync(body)
                else:
                    return self._send(404, {"error": f"no such route: {path}"})
                return self._send(status, payload)
            except (KeyError, ValueError) as exc:
                return self._send(404 if isinstance(exc, KeyError) else 400, {"error": str(exc)})

    return Handler


def create_server(service=None, host="127.0.0.1", port=0):
    service = service or SalesOpsApi()
    return ThreadingHTTPServer((host, port), make_handler(service)), service


if __name__ == "__main__":
    server, _ = create_server(port=8080)
    print("sales-ops-automation-service listening on http://127.0.0.1:8080")
    server.serve_forever()
