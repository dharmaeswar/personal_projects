"""Low-latency serving API (stdlib http.server, JSON).

GET  /signals/<user_id>  merged, consented signals for a user
POST /events             ingest one raw event (validated, quarantined
                         on failure, never stored unvalidated)
GET  /events-manager?user=<user_id>
                         HTML Events Manager page: activity, verification,
                         troubleshooting hints
POST /events/verify      send one test conversion event, confirm arrival
GET  /health             store + pipeline state

Consent is enforced at serve time and every serve is audit-logged.
Latency here is in-process (local JSON store), not a production SLA.
"""
from __future__ import annotations

import json
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from .batch import build_batch_signals, build_user_context
from .events_manager import (
    diagnose_user,
    render_events_manager_html,
    verify_test_event,
)
from .ingest import ingest_batch
from .models import Consent
from .privacy import filter_by_consent
from .realtime import merge_signals, realtime_signals
from .store import Store


class SignalServer:
    def __init__(self, store: Store, consents: dict[str, Consent],
                 run_id: str = "serve", now: datetime | None = None):
        self.store = store
        self.consents = consents
        self.run_id = run_id
        self.now = now or datetime.now()

    def signals_for_user(self, user_id: str) -> tuple[list[dict], list[str]]:
        """Return (served signals as dicts, withheld categories)."""
        consent = self.consents.get(user_id, Consent(user_id=user_id))
        events = self.store.events()
        profile = build_user_context(user_id, events, consent, self.run_id, self.now)
        batch = build_batch_signals(profile, self.run_id)
        realtime = realtime_signals(user_id, events, consent, self.run_id, self.now)
        merged = merge_signals(batch, realtime)
        # Withheld = categories the user has events in but did not consent to.
        from .privacy import category_of
        withheld = sorted({category_of(e.event_type) for e in events
                           if e.user_id == user_id and not consent.allows(category_of(e.event_type))})
        served = filter_by_consent(merged, consent)
        self.store.audit({"action": "serve", "user_id": user_id,
                          "served": len(served), "withheld_categories": withheld,
                          "at": self.now.isoformat()})
        return [{"signal_type": s.signal_type, "value": s.value,
                 "score": s.score, "source": s.source} for s in served], withheld

    def ingest_one(self, raw: dict):
        accepted, quarantined = ingest_batch([raw], self.store.event_ids(), now=self.now)
        if accepted:
            self.store.add_events(accepted)
        return accepted, quarantined

    def events_manager(self, user_id: str) -> dict:
        """Events Manager activity summary for one advertiser/user."""
        return diagnose_user(self, user_id, now=self.now)

    def verify_test_event(self, raw: dict) -> dict:
        """Verify one test conversion event end to end."""
        return verify_test_event(self, raw, now=self.now)

    def health(self) -> dict:
        return {"events": len(self.store.data["events"]),
                "profiles": len(self.store.data["profiles"]),
                "signals": len(self.store.data["signals"]),
                "audit_entries": len(self.store.data["audit"])}


def make_handler(server: SignalServer):
    class Handler(BaseHTTPRequestHandler):
        def _send(self, status: int, payload: dict):
            body = json.dumps(payload).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _send_html(self, status: int, body: str):
            encoded = body.encode()
            self.send_response(status)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(encoded)))
            self.end_headers()
            self.wfile.write(encoded)

        def do_GET(self):
            parsed = urlparse(self.path)
            if parsed.path == "/health":
                self._send(200, server.health())
            elif parsed.path == "/events-manager":
                user_id = parse_qs(parsed.query).get("user", [""])[0]
                summary = server.events_manager(user_id)
                self._send_html(200, render_events_manager_html(user_id, summary))
            elif self.path.startswith("/signals/"):
                user_id = self.path.split("/signals/")[1].split("/")[0]
                served, withheld = server.signals_for_user(user_id)
                self._send(200, {"user_id": user_id, "signals": served,
                                 "withheld_categories": withheld})
            else:
                self._send(404, {"error": "not found"})

        def do_POST(self):
            if self.path == "/events/verify":
                length = int(self.headers.get("Content-Length", 0))
                raw = json.loads(self.rfile.read(length) or b"{}")
                verdict = server.verify_test_event(raw)
                self._send(200 if verdict["status"] == "verified" else 400, verdict)
                return
            if self.path != "/events":
                self._send(404, {"error": "not found"})
                return
            length = int(self.headers.get("Content-Length", 0))
            raw = json.loads(self.rfile.read(length) or b"{}")
            accepted, quarantined = server.ingest_one(raw)
            self._send(200 if accepted else 400,
                       {"accepted": len(accepted),
                        "quarantined": [q["reasons"] for q in quarantined]})

        def log_message(self, *args):  # keep test output clean
            pass

    return Handler


def serve(store: Store, consents: dict, host: str = "127.0.0.1", port: int = 8000):
    httpd = ThreadingHTTPServer((host, port), make_handler(SignalServer(store, consents)))
    print(f"Serving on http://{host}:{port}  (GET /signals/<user_id>, "
          f"GET /events-manager?user=<user_id>, POST /events/verify, GET /health)")
    httpd.serve_forever()
