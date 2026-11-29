"""Versioned REST API for the device-connectivity service (stdlib only).

Endpoints (all under ``/v1``; the version is in the path and echoed in
the ``X-API-Version`` header so clients can pin a contract):
  POST /v1/token                          OAuth2 client-credentials grant
  POST /v1/devices                        register a device
  GET  /v1/devices/{id}/config            latest (or ?version=N) config
  PUT  /v1/devices/{id}/config            store a new config version
  POST /v1/devices/{id}/telemetry         ingest a telemetry batch
  POST /v1/devices/{id}/logs              ingest a log batch
  POST /v1/devices/{id}/commands          enqueue a command for a device
  GET  /v1/devices/{id}/commands          list pending commands
  POST /v1/devices/{id}/commands/{n}/ack  acknowledge a command
  GET  /health                            liveness probe (no auth)
  GET  /metrics                           service counts (no auth)

Every mutating write is audit-logged by the store, and telemetry
ingestion honours the ``Idempotency-Key`` header so a device retry
never double-counts a batch.
"""
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from .auth import AuthError, TokenService
from .store import Store

API_VERSION = "v1"

SCOPES = {
    ("POST", "/v1/token"): None,  # client credentials, not a bearer token
    ("POST", "/v1/devices"): "devices:write",
    ("GET", "/v1/devices/{id}/config"): "devices:read",
    ("PUT", "/v1/devices/{id}/config"): "devices:write",
    ("POST", "/v1/devices/{id}/telemetry"): "telemetry:write",
    ("POST", "/v1/devices/{id}/logs"): "logs:write",
    ("POST", "/v1/devices/{id}/commands"): "commands:write",
    ("GET", "/v1/devices/{id}/commands"): "commands:read",
    ("POST", "/v1/devices/{id}/commands/{n}/ack"): "commands:write",
}


class ConnectivityService:
    """Owns the store, the token service, and the HTTP server."""

    def __init__(self, store=None, secret="dev-only-secret-change-me",
                 host="127.0.0.1", port=0):
        self.store = store or Store()
        self.tokens = TokenService(secret)
        self.host = host
        self.port = port
        self._httpd = None
        self._thread = None

    def register_client(self, client_id, client_secret, scopes):
        self.tokens.register_client(client_id, client_secret, scopes)

    def start(self):
        service = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *args):  # keep test output clean
                pass

            def _send(self, status, payload):
                body = json.dumps(payload).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("X-API-Version", API_VERSION)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def _read_json(self):
                length = int(self.headers.get("Content-Length") or 0)
                if not length:
                    return {}
                return json.loads(self.rfile.read(length).decode())

            def _bearer(self, required_scope):
                auth = self.headers.get("Authorization", "")
                if not auth.startswith("Bearer "):
                    raise AuthError("missing bearer token")
                return service.tokens.verify_token(auth[7:], required_scope)

            def _route(self, method):
                parts = [p for p in urlparse(self.path).path.split("/") if p]
                if parts == ["health"]:
                    return ("health", {})
                if parts == ["metrics"]:
                    return ("metrics", {})
                if parts == ["v1", "token"] and method == "POST":
                    return ("token", {})
                if parts == ["v1", "devices"] and method == "POST":
                    return ("register_device", {})
                if len(parts) == 4 and parts[0] == "v1" and parts[1] == "devices":
                    device_id, action = parts[2], parts[3]
                    if action == "config":
                        return ("config", {"device_id": device_id})
                    if action == "telemetry":
                        return ("telemetry", {"device_id": device_id})
                    if action == "logs":
                        return ("logs", {"device_id": device_id})
                    if action == "commands":
                        return ("commands", {"device_id": device_id})
                if (len(parts) == 6 and parts[0] == "v1" and parts[1] == "devices"
                        and parts[3] == "commands" and parts[5] == "ack"):
                    return ("ack", {"device_id": parts[2],
                                    "command_id": int(parts[4])})
                return (None, {})

            def _handle(self, method):
                try:
                    name, params = self._route(method)
                    if name is None:
                        return self._send(404, {"error": "not_found"})
                    if name == "health":
                        return self._send(200, {"status": "ok",
                                                "version": API_VERSION})
                    if name == "metrics":
                        return self._send(200, {
                            "devices": service.store.device_count(),
                            "telemetry_rows": service.store.telemetry_count(),
                            "log_rows": service.store.log_count(),
                        })
                    if name == "token":
                        body = self._read_json()
                        client_id = body.get("client_id")
                        secret = body.get("client_secret")
                        if not service.tokens.authenticate_client(client_id, secret):
                            return self._send(401, {"error": "invalid_client"})
                        scopes = service.tokens.client_scopes(client_id)
                        token = service.tokens.issue_token(client_id, scopes)
                        return self._send(200, {
                            "access_token": token, "token_type": "Bearer",
                            "expires_in": service.tokens.default_ttl,
                            "scope": " ".join(scopes),
                        })
                    scope_key = (method, self._route_template(name))
                    required = SCOPES.get(scope_key)
                    claims = self._bearer(required)
                    actor = claims.get("sub", "unknown")
                    device_id = params.get("device_id")
                    if name == "register_device":
                        body = self._read_json()
                        device = service.store.register_device(
                            body["device_id"], body.get("model", "unknown"),
                            body.get("site"))
                        service.store.audit(actor, "device.register",
                                            body["device_id"])
                        return self._send(201, device)
                    if name == "config" and method == "GET":
                        version = parse_qs(urlparse(self.path).query).get("version")
                        config = service.store.get_config(
                            device_id, int(version[0]) if version else None)
                        if config is None:
                            return self._send(404, {"error": "config_not_found"})
                        return self._send(200, config)
                    if name == "config" and method == "PUT":
                        body = self._read_json()
                        version = service.store.put_config(
                            device_id, body.get("config", {}), actor=actor)
                        return self._send(200, {"device_id": device_id,
                                                "version": version})
                    if name == "telemetry":
                        body = self._read_json()
                        key = self.headers.get("Idempotency-Key")
                        inserted = service.store.ingest_telemetry(
                            device_id, body.get("samples", []), key)
                        return self._send(200, {
                            "inserted": inserted,
                            "duplicates_skipped": len(body.get("samples", [])) - inserted,
                        })
                    if name == "logs":
                        body = self._read_json()
                        count = service.store.ingest_logs(
                            device_id, body.get("entries", []))
                        return self._send(200, {"inserted": count})
                    if name == "commands" and method == "POST":
                        body = self._read_json()
                        command_id = service.store.enqueue_command(
                            device_id, body["command"],
                            body.get("payload"), actor=actor)
                        return self._send(201, {"id": command_id,
                                                "device_id": device_id,
                                                "command": body["command"],
                                                "status": "pending"})
                    if name == "commands" and method == "GET":
                        return self._send(200, {"commands":
                            service.store.pending_commands(device_id)})
                    if name == "ack":
                        # Drain the (empty) request body so the keep-alive
                        # connection stays in sync for the next request.
                        self._read_json()
                        acked = service.store.ack_command(
                            params["command_id"], device_id)
                        if not acked:
                            return self._send(404, {"error": "command_not_found"})
                        return self._send(200, {"acked": True})
                    return self._send(404, {"error": "not_found"})
                except AuthError as exc:
                    return self._send(401, {"error": str(exc)})
                except (KeyError, ValueError, json.JSONDecodeError) as exc:
                    return self._send(400, {"error": "bad_request: %s" % exc})

            @staticmethod
            def _route_template(name):
                return {
                    "register_device": "/v1/devices",
                    "config": "/v1/devices/{id}/config",
                    "telemetry": "/v1/devices/{id}/telemetry",
                    "logs": "/v1/devices/{id}/logs",
                    "commands": "/v1/devices/{id}/commands",
                    "ack": "/v1/devices/{id}/commands/{n}/ack",
                }[name]

            def do_GET(self):
                self._handle("GET")

            def do_POST(self):
                self._handle("POST")

            def do_PUT(self):
                self._handle("PUT")

        self._httpd = ThreadingHTTPServer((self.host, self.port), Handler)
        self._thread = threading.Thread(target=self._httpd.serve_forever,
                                        daemon=True)
        self._thread.start()
        return self

    @property
    def actual_port(self):
        return self._httpd.server_address[1] if self._httpd else None

    def stop(self):
        if self._httpd:
            self._httpd.shutdown()
            self._httpd.server_close()
        if self._thread:
            self._thread.join(timeout=2)
