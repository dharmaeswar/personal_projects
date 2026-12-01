"""HTTP API for the healthcare-payments AI service.

A standard-library HTTP service standing in for the Spring Boot REST API
the Waystar JD describes: claim intake, claim lookup, denial-risk scoring,
explanation, and a GraphQL-style query endpoint. No framework is installed
here, so routing is hand-rolled; the endpoint shapes mirror Spring Boot
conventions (JSON bodies, 201 on create, 404 on missing, 422 on bad input).
"""

from __future__ import annotations

import json
from datetime import date
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from .claims import Claim, ClaimValidationError
from .events import EventLog
from .explainer import evaluate_explanation, generate_explanation
from .scorer import risk_band, score_claim
from .service import adjudicate_claim, process_claim
from .store import ClaimStore


def claim_to_dict(claim: Claim) -> dict:
    return {
        "claim_id": claim.claim_id,
        "member_id": claim.member_id,
        "provider_npi": claim.provider_npi,
        "payer_id": claim.payer_id,
        "procedure_code": claim.procedure_code,
        "diagnosis_code": claim.diagnosis_code,
        "place_of_service": claim.place_of_service,
        "billed_amount": claim.billed_amount,
        "service_date": claim.service_date.isoformat(),
        "submitted_date": claim.submitted_date.isoformat(),
        "prior_auth": claim.prior_auth,
        "status": claim.status,
        "denial_reason": claim.denial_reason,
        "denial_risk": claim.denial_risk,
        "tags": claim.tags,
    }


def claim_from_dict(data: dict) -> Claim:
    return Claim(
        claim_id=str(data["claim_id"]),
        member_id=str(data["member_id"]),
        provider_npi=str(data["provider_npi"]),
        payer_id=str(data["payer_id"]),
        procedure_code=str(data["procedure_code"]),
        diagnosis_code=str(data["diagnosis_code"]),
        place_of_service=str(data["place_of_service"]),
        billed_amount=float(data["billed_amount"]),
        service_date=date.fromisoformat(str(data["service_date"])),
        submitted_date=date.fromisoformat(str(data["submitted_date"])),
        prior_auth=bool(data.get("prior_auth", False)),
        tags=list(data.get("tags", [])),
    )


def make_handler(store: ClaimStore, events: EventLog):
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *args):  # keep test output clean
            pass

        def _send(self, status: int, payload: dict) -> None:
            body = json.dumps(payload).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _read_json(self) -> dict:
            length = int(self.headers.get("Content-Length") or 0)
            raw = self.rfile.read(length) if length else b"{}"
            return json.loads(raw.decode("utf-8") or "{}")

        def do_GET(self):
            if self.path == "/health":
                self._send(200, {"status": "ok"})
            elif self.path.startswith("/claims/"):
                claim_id = self.path.split("/claims/", 1)[1].split("/")[0]
                claim = store.get(claim_id)
                if claim is None:
                    self._send(404, {"error": f"claim {claim_id} not found"})
                else:
                    self._send(200, claim_to_dict(claim))
            elif self.path.startswith("/claims"):
                status = self.path.split("status=", 1)[1] if "status=" in self.path else "RECEIVED"
                claims = store.list_by_status(status)
                self._send(200, {"claims": [claim_to_dict(c) for c in claims]})
            else:
                self._send(404, {"error": "unknown route"})

        def do_POST(self):
            try:
                data = self._read_json()
            except (json.JSONDecodeError, ValueError):
                self._send(400, {"error": "request body is not valid JSON"})
                return
            if self.path == "/claims":
                try:
                    claim = claim_from_dict(data)
                    result = process_claim(claim, store, events)
                except (KeyError, ValueError, ClaimValidationError) as exc:
                    self._send(422, {"error": str(exc)})
                    return
                self._send(201, {
                    "claim": claim_to_dict(result["claim"]),
                    "denial_risk": result["denial_risk"],
                    "risk_band": result["risk_band"],
                    "drivers": result["drivers"],
                    "explanation": result["explanation"],
                    "evaluation_passed": result["evaluation"]["passed"],
                })
            elif self.path.startswith("/claims/") and self.path.endswith("/adjudicate"):
                claim_id = self.path.split("/claims/", 1)[1].split("/")[0]
                claim = adjudicate_claim(
                    claim_id, bool(data.get("approved", False)),
                    str(data.get("reason") or ""), store, events,
                )
                if claim is None:
                    self._send(404, {"error": f"claim {claim_id} not found"})
                else:
                    self._send(200, claim_to_dict(claim))
            elif self.path == "/graphql":
                self._handle_graphql(data)
            else:
                self._send(404, {"error": "unknown route"})

        def _handle_graphql(self, data: dict) -> None:
            # GraphQL-style query: { "query": "{ claim(id: \"CLM-1\") { ... } }" }
            # Supports claim-by-id and claims-by-status; unknown fields 400.
            query = str(data.get("query", ""))
            if "claim(" in query and "id:" in query:
                claim_id = query.split('id:', 1)[1].split('"')[1]
                claim = store.get(claim_id)
                if claim is None:
                    self._send(200, {"data": {"claim": None},
                                     "errors": [{"message": "claim not found"}]})
                else:
                    payload = claim_to_dict(claim)
                    if "denial_risk" in query or "denialRisk" in query:
                        probability, _ = score_claim(claim)
                        payload["denial_risk"] = round(probability, 4)
                        payload["risk_band"] = risk_band(probability)
                    self._send(200, {"data": {"claim": payload}})
            elif "claimsByStatus" in query:
                status = query.split("status:", 1)[1].split('"')[1]
                claims = store.list_by_status(status)
                self._send(200, {"data": {"claimsByStatus": [
                    claim_to_dict(c) for c in claims]}})
            else:
                self._send(400, {"errors": [{"message": "unsupported query"}]})

    return Handler


def run_server(host: str = "127.0.0.1", port: int = 8080,
               store: ClaimStore | None = None,
               events: EventLog | None = None) -> ThreadingHTTPServer:
    server = ThreadingHTTPServer(
        (host, port),
        make_handler(store or ClaimStore(), events or EventLog()),
    )
    print(f"Healthcare Payments AI Service on http://{host}:{port}")
    server.serve_forever()
    return server
