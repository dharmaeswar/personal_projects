"""JSON API over the identity graph, profiles, and segments.

Built on the standard-library ``http.server`` so the project runs
anywhere Python does, with no framework install. The service object is
transport-independent: tests exercise it directly, and one test makes a
real HTTP round-trip through the handler.

The service keeps every accepted event and rebuilds the graph and
profiles after each batch. Rebuilding from the full event history keeps
cluster merges trivially correct — a link that joins two clusters in a
later batch can never strand counts in a retired cluster ID — at the
cost of an O(n) rebuild, the right trade at this scale and the honest
one to document.

Endpoints
---------
- ``GET  /health``                    -> {"status": "ok"}
- ``GET  /clusters``                  -> every cluster with its profile
- ``GET  /quarantine``                -> quarantined rows with reasons
- ``GET  /metrics``                   -> counters + latency percentiles
- ``POST /events``                    -> ingest a batch of raw events;
  returns the ingest report (accepted / quarantined / threshold flag)
- ``GET  /identities/{type}/{value}`` -> cluster ID, member identifiers,
  and the aggregated profile for one identifier (404 if unknown)
- ``POST /segments/evaluate``         -> body {"segments": {name: rule}};
  returns {name: [cluster IDs]}
"""

from __future__ import annotations

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Dict, List, Optional
from urllib.parse import unquote, urlparse

from .graph import IdentityGraph, make_identifier
from .ingest import ingest
from .metrics import MetricsRegistry
from .profiles import IdentityProfile, build_profiles
from .segments import Segment, evaluate_segments


class IdentityService:
    def __init__(self) -> None:
        self.graph = IdentityGraph()
        self.profiles: Dict[str, IdentityProfile] = {}
        self.metrics = MetricsRegistry()
        self._accepted_events: List[dict] = []
        # Quarantined rows, newest first, capped so a bad feed cannot
        # grow this list without bound. The dashboard reads it back
        # through GET /quarantine instead of re-running ingest.
        self._quarantined: List[dict] = []

    def ingest_events(self, events: list, quarantine_threshold: float = 0.05) -> dict:
        with self.metrics.timer("ingest_batch_seconds"):
            report = ingest(events, quarantine_threshold=quarantine_threshold)
            self._accepted_events.extend(report.accepted)
            self._quarantined = [
                {"event": item.event, "reason": item.reason}
                for item in report.quarantined
            ] + self._quarantined
            self._quarantined = self._quarantined[:500]
            self.graph = IdentityGraph()
            self.profiles = build_profiles(self.graph, self._accepted_events)
        self.metrics.incr("events_accepted", len(report.accepted))
        self.metrics.incr("events_quarantined", len(report.quarantined))
        return report.summary()

    def lookup(self, id_type: str, value: str) -> Optional[dict]:
        with self.metrics.timer("lookup_seconds"):
            ident = make_identifier(id_type, value)
            if ident not in self.graph._uf:  # unknown identifier
                self.metrics.incr("lookup_miss")
                return None
            cluster_id = self.graph.cluster_id(ident)
            profile = self.profiles.get(cluster_id)
            self.metrics.incr("lookup_hit")
            return {
                "cluster_id": cluster_id,
                "identifiers": self.graph.members(ident),
                "profile": profile.to_dict() if profile else None,
            }

    def evaluate(self, segment_rules: Dict[str, dict]) -> Dict[str, list]:
        with self.metrics.timer("segment_evaluate_seconds"):
            segments = [
                Segment.from_dict(name, rule) for name, rule in segment_rules.items()
            ]
            result = evaluate_segments(self.profiles, segments)
            self.metrics.incr("segment_evaluations")
            return result

    def list_clusters(self) -> List[dict]:
        """Every resolved cluster with its profile, most events first."""
        profiles = sorted(
            self.profiles.values(),
            key=lambda p: (-p.event_count, p.cluster_id),
        )
        return [profile.to_dict() for profile in profiles]

    def quarantined(self) -> List[dict]:
        """Quarantined rows with their failure reasons, newest first."""
        return list(self._quarantined)


def make_handler(service: IdentityService):
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *args):  # keep test/demo output clean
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
            return json.loads(raw.decode("utf-8"))

        def do_GET(self):  # noqa: N802 - http.server API
            path = urlparse(self.path).path
            if path == "/health":
                return self._send(200, {"status": "ok"})
            if path == "/metrics":
                return self._send(200, service.metrics.snapshot())
            if path == "/clusters":
                return self._send(200, {"clusters": service.list_clusters()})
            if path == "/quarantine":
                return self._send(200, {"quarantined": service.quarantined()})
            parts = [unquote(p) for p in path.split("/") if p]
            if len(parts) == 3 and parts[0] == "identities":
                try:
                    result = service.lookup(parts[1], parts[2])
                except ValueError as exc:
                    return self._send(400, {"error": str(exc)})
                if result is None:
                    return self._send(404, {"error": "unknown identifier"})
                return self._send(200, result)
            return self._send(404, {"error": "not found"})

        def do_POST(self):  # noqa: N802 - http.server API
            path = urlparse(self.path).path
            try:
                payload = self._read_json()
            except (ValueError, UnicodeDecodeError):
                return self._send(400, {"error": "request body is not valid JSON"})
            if path == "/events":
                events = payload.get("events")
                if not isinstance(events, list):
                    return self._send(400, {"error": "'events' must be a list"})
                threshold = payload.get("quarantine_threshold", 0.05)
                return self._send(200, service.ingest_events(events, threshold))
            if path == "/segments/evaluate":
                rules = payload.get("segments")
                if not isinstance(rules, dict) or not rules:
                    return self._send(400, {"error": "'segments' must be a non-empty object"})
                try:
                    return self._send(200, service.evaluate(rules))
                except ValueError as exc:
                    return self._send(400, {"error": str(exc)})
            return self._send(404, {"error": "not found"})

    return Handler


def serve(host: str = "127.0.0.1", port: int = 8080) -> ThreadingHTTPServer:
    service = IdentityService()
    return ThreadingHTTPServer((host, port), make_handler(service))


if __name__ == "__main__":
    server = serve()
    print("listening on", server.server_address)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass

