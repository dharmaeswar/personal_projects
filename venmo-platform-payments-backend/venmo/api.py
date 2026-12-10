"""HTTP API for the payments platform, in the shape of a Flask/Django
REST service. Implemented on the standard library only (no Flask
installed here), with the routing factored into a pure `handle()` so
tests can call it without opening a socket.

Routes:
  GET  /health
  POST /v1/users                      {display_name, email, phone}
  POST /v1/users/{id}/verify          {documents: [...]}
  POST /v1/users/{id}/fund            {amount}
  GET  /v1/users/{id}/balance
  POST /v1/payments                  {sender, recipient, amount, note, idempotency_key}
  GET  /v1/payments/{id}
  POST /v1/requests                  {requester, payer, amount, note}
  POST /v1/requests/{id}/approve     {idempotency_key}
  POST /v1/requests/{id}/decline
  POST /v1/payments/{id}/refund
  POST /v1/payments/{id}/disputes   {opened_by, reason, description, idempotency_key}
  GET  /v1/disputes/{id}            customer-facing status view
  POST /v1/disputes/{id}/evidence   {actor, note}
  POST /v1/disputes/{id}/review     {actor}
  POST /v1/disputes/{id}/resolve    {outcome: refund|denied, actor}
  POST /v1/disputes/{id}/withdraw   {actor}
"""
from __future__ import annotations

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from .auth import ApiKeyAuth, AuthError
from .disputes import DisputeService
from .payments import PaymentService


def _payment_view(p) -> dict:
    return {"payment_id": p.payment_id, "sender": p.sender,
            "recipient": p.recipient, "amount": str(p.amount),
            "note": p.note, "status": p.status, "review": p.review,
            "created_at": p.created_at}


def _request_view(r) -> dict:
    return {"request_id": r.request_id, "requester": r.requester,
            "payer": r.payer, "amount": str(r.amount), "note": r.note,
            "status": r.status}


class Api:
    def __init__(self, service: PaymentService | None = None,
                 auth: ApiKeyAuth | None = None) -> None:
        self.service = service or PaymentService()
        # Auth is optional: without it every route is open (the original
        # behaviour, used by the demo and the older tests). With it,
        # /health stays public, GET routes need the "read" scope and
        # POST routes need "write", and each call spends one rate-limit
        # token from the caller's key.
        self.auth = auth
        self.disputes = DisputeService(self.service)

    def handle(self, method: str, path: str, body: dict | None = None,
               headers: dict | None = None) -> tuple[int, dict]:
        body = body or {}
        parts = [p for p in path.split("/") if p]
        try:
            if method == "GET" and parts == ["health"]:
                return 200, {"status": "ok"}
            if self.auth is not None:
                scope = "read" if method == "GET" else "write"
                try:
                    self.auth.authorize(headers, scope)
                except AuthError as exc:
                    payload = {"error": str(exc)}
                    if getattr(exc, "retry_after_seconds", None) is not None:
                        payload["retry_after_seconds"] = round(
                            exc.retry_after_seconds, 2)
                    return exc.status, payload
            if method == "POST" and parts == ["v1", "users"]:
                user = self.service.identities.register(
                    body["display_name"], body["email"], body["phone"])
                return 201, {"user_id": user.user_id, "display_name": user.display_name,
                             "email": user.email, "level": user.level}
            if method == "POST" and len(parts) == 4 and parts[:2] == ["v1", "users"] \
                    and parts[3] == "verify":
                user = self.service.identities.verify(parts[2], body.get("documents", []))
                return 200, {"user_id": user.user_id, "level": user.level}
            if method == "POST" and len(parts) == 4 and parts[:2] == ["v1", "users"] \
                    and parts[3] == "fund":
                entry = self.service.ledger.fund(parts[2], body["amount"], "api-fund")
                self.service._invalidate_balance(parts[2])
                return 200, {"user_id": parts[2], "balance": str(self.service.balance(parts[2])),
                             "entry_id": entry.entry_id}
            if method == "GET" and len(parts) == 4 and parts[:2] == ["v1", "users"] \
                    and parts[3] == "balance":
                return 200, {"user_id": parts[2],
                             "balance": str(self.service.balance(parts[2]))}
            if method == "POST" and parts == ["v1", "payments"]:
                payment = self.service.send(
                    body["sender"], body["recipient"], body["amount"],
                    note=body.get("note", ""),
                    idempotency_key=body.get("idempotency_key"))
                return 201, _payment_view(payment)
            if method == "GET" and len(parts) == 3 and parts[:2] == ["v1", "payments"]:
                payment = self.service.payments[parts[2]]
                return 200, _payment_view(payment)
            if method == "POST" and len(parts) == 4 and parts[:2] == ["v1", "payments"] \
                    and parts[3] == "refund":
                payment = self.service.refund(parts[2])
                return 200, _payment_view(payment)
            if method == "POST" and parts == ["v1", "requests"]:
                req = self.service.request_money(
                    body["requester"], body["payer"], body["amount"],
                    note=body.get("note", ""))
                return 201, _request_view(req)
            if method == "POST" and len(parts) == 4 and parts[:2] == ["v1", "requests"] \
                    and parts[3] == "approve":
                payment = self.service.approve_request(
                    parts[2], idempotency_key=body.get("idempotency_key"))
                return 200, _payment_view(payment)
            if method == "POST" and len(parts) == 4 and parts[:2] == ["v1", "requests"] \
                    and parts[3] == "decline":
                req = self.service.decline_request(parts[2])
                return 200, _request_view(req)
            if method == "POST" and len(parts) == 4 and parts[:2] == ["v1", "payments"] \
                    and parts[3] == "disputes":
                dispute = self.disputes.open_dispute(
                    parts[2], body["opened_by"], body["reason"],
                    description=body.get("description", ""),
                    idempotency_key=body.get("idempotency_key"))
                return 201, self.disputes.customer_status(dispute.dispute_id)
            if method == "GET" and len(parts) == 3 and parts[:2] == ["v1", "disputes"]:
                return 200, self.disputes.customer_status(parts[2])
            if method == "POST" and len(parts) == 4 and parts[:2] == ["v1", "disputes"] \
                    and parts[3] == "evidence":
                dispute = self.disputes.add_evidence(
                    parts[2], body["actor"], body["note"])
                return 200, self.disputes.customer_status(dispute.dispute_id)
            if method == "POST" and len(parts) == 4 and parts[:2] == ["v1", "disputes"] \
                    and parts[3] == "review":
                dispute = self.disputes.start_review(
                    parts[2], actor=body.get("actor", "ops"))
                return 200, self.disputes.customer_status(dispute.dispute_id)
            if method == "POST" and len(parts) == 4 and parts[:2] == ["v1", "disputes"] \
                    and parts[3] == "resolve":
                dispute = self.disputes.resolve(
                    parts[2], body["outcome"], actor=body.get("actor", "ops"))
                return 200, self.disputes.customer_status(dispute.dispute_id)
            if method == "POST" and len(parts) == 4 and parts[:2] == ["v1", "disputes"] \
                    and parts[3] == "withdraw":
                dispute = self.disputes.withdraw(parts[2], body["actor"])
                return 200, self.disputes.customer_status(dispute.dispute_id)
            return 404, {"error": f"no route for {method} {path}"}
        except (KeyError, ValueError) as exc:
            return 400, {"error": str(exc)}

    def serve(self, host: str = "127.0.0.1", port: int = 8080) -> None:
        api = self

        class Handler(BaseHTTPRequestHandler):
            def _dispatch(self, method: str) -> None:
                length = int(self.headers.get("Content-Length") or 0)
                raw = self.rfile.read(length) if length else b"{}"
                try:
                    body = json.loads(raw or b"{}")
                except json.JSONDecodeError:
                    body = {}
                status, payload = api.handle(method, self.path, body,
                                             dict(self.headers))
                data = json.dumps(payload).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def do_GET(self) -> None:
                self._dispatch("GET")

            def do_POST(self) -> None:
                self._dispatch("POST")

            def log_message(self, *args) -> None:  # keep stdout clean
                pass

        ThreadingHTTPServer((host, port), Handler).serve_forever()


if __name__ == "__main__":
    Api().serve()
