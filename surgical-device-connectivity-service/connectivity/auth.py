"""OAuth2-style client-credentials auth and HS256 JWT tokens (stdlib only).

The service issues short-lived bearer tokens to registered clients
(devices and enterprise integrations) after a client-credentials grant,
mirroring the OAuth2 flow the Intuitive role describes. Tokens carry
scopes (``devices:read``, ``telemetry:write``, ...) so each endpoint can
enforce least privilege. HS256 is used here because it needs no external
dependency; in production the same interface fronts an RSA-signed issuer.
"""
import base64
import hashlib
import hmac
import json
import secrets
import time


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


class AuthError(Exception):
    """Raised when a token is missing, malformed, expired, or out of scope."""


class TokenService:
    """Issues and verifies JWT access tokens for registered OAuth2 clients."""

    def __init__(self, secret, issuer="device-connectivity", default_ttl=3600):
        self.secret = secret.encode() if isinstance(secret, str) else secret
        self.issuer = issuer
        self.default_ttl = default_ttl
        self._revoked = set()  # revoked jti values
        self._clients = {}  # client_id -> {"secret_hash": ..., "scopes": [...]}

    def register_client(self, client_id, client_secret, scopes):
        """Register a client (device or integration) with its allowed scopes."""
        self._clients[client_id] = {
            "secret_hash": hashlib.sha256(client_secret.encode()).hexdigest(),
            "scopes": list(scopes),
        }

    def authenticate_client(self, client_id, client_secret):
        """Check a client-credentials grant. Returns False, never raises."""
        entry = self._clients.get(client_id)
        if entry is None:
            return False
        digest = hashlib.sha256(client_secret.encode()).hexdigest()
        return hmac.compare_digest(entry["secret_hash"], digest)

    def client_scopes(self, client_id):
        entry = self._clients.get(client_id)
        return list(entry["scopes"]) if entry else []

    def issue_token(self, client_id, scopes, ttl=None, now=None):
        """Issue a signed JWT for a client, restricted to the given scopes."""
        now = int(now if now is not None else time.time())
        header = {"alg": "HS256", "typ": "JWT"}
        payload = {
            "iss": self.issuer,
            "sub": client_id,
            "iat": now,
            "exp": now + (ttl if ttl is not None else self.default_ttl),
            "scope": " ".join(scopes),
            "jti": secrets.token_hex(8),
        }
        signing_input = (
            _b64url(json.dumps(header, separators=(",", ":")).encode())
            + "."
            + _b64url(json.dumps(payload, separators=(",", ":")).encode())
        )
        signature = hmac.new(self.secret, signing_input.encode(), hashlib.sha256).digest()
        return signing_input + "." + _b64url(signature)

    def verify_token(self, token, required_scope=None, now=None):
        """Verify signature, expiry, revocation, and (optionally) a scope."""
        now = int(now if now is not None else time.time())
        try:
            header_b64, payload_b64, signature_b64 = token.split(".")
        except ValueError:
            raise AuthError("malformed token")
        signing_input = header_b64 + "." + payload_b64
        expected = hmac.new(self.secret, signing_input.encode(), hashlib.sha256).digest()
        if not hmac.compare_digest(expected, _b64url_decode(signature_b64)):
            raise AuthError("bad signature")
        payload = json.loads(_b64url_decode(payload_b64))
        if payload.get("exp", 0) <= now:
            raise AuthError("token expired")
        if payload.get("jti") in self._revoked:
            raise AuthError("token revoked")
        if required_scope:
            scopes = set(payload.get("scope", "").split())
            if required_scope not in scopes:
                raise AuthError("missing scope: %s" % required_scope)
        return payload

    def revoke(self, token):
        """Revoke a token by its jti so later verification fails."""
        payload = json.loads(_b64url_decode(token.split(".")[1]))
        self._revoked.add(payload["jti"])
