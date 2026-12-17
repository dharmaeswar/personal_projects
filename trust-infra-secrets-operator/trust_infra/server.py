# HTTP API for the secrets operator (Python standard library only).
#
# Endpoints:
#   GET  /health                     liveness check
#   GET  /metrics                    operator counters + store sizes
#   POST /v1/secrets                 {"name", "value"} -> create/rotate secret
#   GET  /v1/secrets/{name}          secret metadata (never the value)
#   POST /v1/secrets/{name}/rotate   {"value"} -> new version
#   POST /v1/certificates            {"name", "subject", ...} -> issue
#   GET  /v1/certificates/{name}     certificate record
#   GET  /v1/certificates            expiring-soon list
#   POST /v1/authz/check             {"service","action","resource"} -> decision
#   POST /v1/reconcile               {"claims": [...]} -> operator pass
#   GET  /v1/audit                   recent audit entries
#
# Reads of a secret value go through the Authorizer: the caller must pass
# X-Service-Identity and the policy must grant read on that secret name.
# Secret VALUES are never returned by GET -- only metadata -- because a
# control plane should not hand values to anything but the workload.
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, unquote

from . import audit, authz, certs, crypto, operator as operator_mod
from .store import Store


class TrustInfraService:
    """Wires the store, crypto, authz and operator together."""

    def __init__(self, store=None, master_key=None, authorizer=None):
        self.store = store or Store()
        self.master_key = master_key or crypto.load_master_key()
        self.authorizer = authorizer or authz.Authorizer()
        self.metrics = {"requests": 0, "denied": 0, "errors": 0}
        self.started_at = time.time()

    # -- secrets ---------------------------------------------------------
    def create_secret(self, name, value, actor="api"):
        envelope = crypto.encrypt(value.encode(), self.master_key)
        version = self.store.put_secret(name, envelope)
        audit.append(self.store, actor, "secret.create", name)
        return {"name": name, "version": version}

    def rotate_secret(self, name, value, actor="api"):
        if self.store.get_secret(name) is None:
            return None
        return self.create_secret(name, value, actor=actor)

    def read_secret_value(self, service, name):
        """Value only when the caller's policy grants read on this secret."""
        decision = self.authorizer.check(service, "read", name)
        if not decision["allowed"]:
            self.metrics["denied"] += 1
            audit.append(self.store, service, "secret.read.denied", name)
            return None, decision
        row = self.store.get_secret(name)
        if row is None:
            return None, {"allowed": True, "reason": "secret not found"}
        value = crypto.decrypt(row["envelope"], self.master_key).decode()
        audit.append(self.store, service, "secret.read", name)
        return value, decision

    # -- certificates ----------------------------------------------------
    def issue_certificate(self, name, subject, validity_days=90, actor="api"):
        cert = certs.issue_certificate(self.store, name, subject,
                                       validity_days=validity_days)
        audit.append(self.store, actor, "certificate.issue", name)
        return cert

    # -- reconcile / metrics ---------------------------------------------
    def reconcile(self, claims, actor="trust-operator"):
        actions, metrics = operator_mod.reconcile(
            self.store, self.master_key, claims, actor=actor)
        return {"actions": actions, "metrics": metrics}

    def snapshot_metrics(self):
        return {
            "uptime_seconds": round(time.time() - self.started_at, 1),
            "requests": self.metrics["requests"],
            "denied": self.metrics["denied"],
            "errors": self.metrics["errors"],
            "secrets": len(self.store.list_secrets()),
            "certificates": len(self.store.list_certificates()),
        }


def make_handler(service):
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *args):  # keep test output clean
            pass

        def _send(self, status, payload):
            body = json.dumps(payload).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _body(self):
            length = int(self.headers.get("Content-Length") or 0)
            if not length:
                return {}
            return json.loads(self.rfile.read(length) or b"{}")

        def do_GET(self):
            service.metrics["requests"] += 1
            path = urlparse(self.path).path
            if path == "/health":
                return self._send(200, {"status": "ok"})
            if path == "/metrics":
                return self._send(200, service.snapshot_metrics())
            if path == "/v1/certificates":
                soon = certs.expiring_soon(service.store)
                return self._send(200, {"expiring_soon": soon})
            if path == "/v1/audit":
                ok, bad = audit.verify_chain(service.store)
                return self._send(200, {"chain_ok": ok, "bad_seq": bad,
                                        "entries": audit.list_entries(
                                            service.store, limit=50)})
            if path.startswith("/v1/secrets/"):
                name = unquote(path[len("/v1/secrets/"):])
                row = service.store.get_secret(name)
                if row is None:
                    return self._send(404, {"error": "secret not found"})
                return self._send(200, {"name": row["name"],
                                        "version": row["version"],
                                        "updated_at": row["updated_at"]})
            if path.startswith("/v1/certificates/"):
                name = unquote(path[len("/v1/certificates/"):])
                cert = service.store.get_certificate(name)
                if cert is None:
                    return self._send(404, {"error": "certificate not found"})
                return self._send(200, cert)
            return self._send(404, {"error": "not found"})

        def do_POST(self):
            service.metrics["requests"] += 1
            path = urlparse(self.path).path
            try:
                data = self._body()
            except (ValueError, json.JSONDecodeError):
                service.metrics["errors"] += 1
                return self._send(400, {"error": "invalid JSON body"})
            if path == "/v1/secrets":
                if not data.get("name") or "value" not in data:
                    return self._send(400, {"error": "name and value required"})
                return self._send(201, service.create_secret(
                    data["name"], data["value"]))
            if path.startswith("/v1/secrets/") and path.endswith("/rotate"):
                name = unquote(path[len("/v1/secrets/"):-len("/rotate")])
                if "value" not in data:
                    return self._send(400, {"error": "value required"})
                out = service.rotate_secret(name, data["value"])
                if out is None:
                    return self._send(404, {"error": "secret not found"})
                return self._send(200, out)
            if path == "/v1/certificates":
                if not data.get("name") or not data.get("subject"):
                    return self._send(400, {"error": "name and subject required"})
                cert = service.issue_certificate(
                    data["name"], data["subject"],
                    validity_days=data.get("validity_days", 90))
                return self._send(201, cert)
            if path == "/v1/authz/check":
                decision = service.authorizer.check(
                    data.get("service", ""), data.get("action", ""),
                    data.get("resource", ""))
                return self._send(200, decision)
            if path == "/v1/reconcile":
                if not isinstance(data.get("claims"), list):
                    return self._send(400, {"error": "claims list required"})
                return self._send(200, service.reconcile(data["claims"]))
            return self._send(404, {"error": "not found"})

    return Handler


def run(host="127.0.0.1", port=8080, service=None):
    service = service or TrustInfraService()
    server = ThreadingHTTPServer((host, port), make_handler(service))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, service
