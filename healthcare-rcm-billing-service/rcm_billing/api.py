"""HTTP API for the RCM billing service (Python standard library only).

Endpoints (all JSON):
- GET  /health                         service + bus health
- POST /claims                         submit an 837 claim record
- GET  /claims/{claim_id}              claim status (member id masked)
- POST /remittances                    post an 835 remittance line
- GET  /reconciliation                 billing reconciliation report
- POST /statements/{claim_id}          generate a patient/provider statement

This mirrors the ASP.NET Core Web API shape the JD asks for — same
resources, same verbs, same status-code contract — implemented with the
standard library so it runs anywhere without a .NET runtime. It does not
claim to be a .NET service.
"""

from __future__ import annotations

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

from .edi import EdiValidationError
from .invoicing import UnpricedProcedureError
from .models import FeeScheduleEntry
from .observability import log_event, new_trace_id
from .service import RcmBillingService

DEFAULT_FEE_SCHEDULE = [
    FeeScheduleEntry(procedure_code="99213", payer_id="PAYER-A", allowed_cents=12500),
    FeeScheduleEntry(procedure_code="99214", payer_id="PAYER-A", allowed_cents=18000),
    FeeScheduleEntry(procedure_code="80053", payer_id="PAYER-A", allowed_cents=9500),
    FeeScheduleEntry(procedure_code="99213", payer_id="PAYER-B", allowed_cents=11000),
    FeeScheduleEntry(procedure_code="99214", payer_id="PAYER-B", allowed_cents=16000),
    FeeScheduleEntry(procedure_code="80053", payer_id="PAYER-B", allowed_cents=8200),
]


def make_service() -> RcmBillingService:
    return RcmBillingService(fee_schedule=list(DEFAULT_FEE_SCHEDULE))


class Handler(BaseHTTPRequestHandler):
    service: RcmBillingService = make_service()

    def log_message(self, *args):  # keep stdout for structured logs only
        pass

    def _send(self, status: int, payload: dict) -> None:
        body = json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _read_json(self) -> dict:
        length = int(self.headers.get("Content-Length") or 0)
        if not length:
            return {}
        return json.loads(self.rfile.read(length) or b"{}")

    def do_GET(self):
        new_trace_id()
        path = urlparse(self.path).path
        if path == "/health":
            return self._send(200, {
                "status": "ok",
                "claims": len(self.service.store.claims),
                "dead_letters": len(self.service.bus.dead_letter_queue),
            })
        if path == "/reconciliation":
            report = self.service.reconciliation_report()
            return self._send(200, {
                "total_billed_cents": report.total_billed_cents,
                "total_paid_cents": report.total_paid_cents,
                "total_outstanding_cents": report.total_outstanding_cents,
                "exception_count": report.exception_count,
                "entries": [
                    {"claim_id": e.claim_id, "billed_cents": e.billed_cents,
                     "paid_cents": e.paid_cents, "status": e.status.value,
                     "reason": e.reason}
                    for e in report.entries
                ],
                "unmatched_remittances": report.unmatched_remittances,
            })
        if path.startswith("/claims/"):
            claim_id = path.split("/claims/", 1)[1]
            claim = self.service.store.claims.get(claim_id)
            if claim is None:
                return self._send(404, {"error": f"unknown claim {claim_id}"})
            return self._send(200, self.service._claim_view(claim))
        return self._send(404, {"error": "not found"})

    def do_POST(self):
        new_trace_id()
        path = urlparse(self.path).path
        try:
            body = self._read_json()
        except json.JSONDecodeError:
            return self._send(400, {"error": "request body is not valid JSON"})
        try:
            if path == "/claims":
                return self._send(201, self.service.submit_claim(body))
            if path == "/remittances":
                report = self.service.post_remittance(body)
                return self._send(201, {
                    "total_billed_cents": report.total_billed_cents,
                    "total_paid_cents": report.total_paid_cents,
                    "total_outstanding_cents": report.total_outstanding_cents,
                    "exception_count": report.exception_count,
                    "unmatched_remittances": report.unmatched_remittances,
                })
            if path.startswith("/statements/"):
                claim_id = path.split("/statements/", 1)[1]
                statement_type = body.get("statement_type", "patient")
                return self._send(201, self.service.generate_statement(claim_id, statement_type))
        except EdiValidationError as exc:
            return self._send(422, {"error": "validation failed", "defects": exc.defects})
        except UnpricedProcedureError as exc:
            return self._send(422, {"error": str(exc)})
        except KeyError as exc:
            return self._send(404, {"error": str(exc)})
        return self._send(404, {"error": "not found"})


def run(host: str = "127.0.0.1", port: int = 8080) -> None:
    server = ThreadingHTTPServer((host, port), Handler)
    log_event("api.listening", host=host, port=port)
    print(f"RCM billing API listening on http://{host}:{port}")
    server.serve_forever()


if __name__ == "__main__":
    run()
