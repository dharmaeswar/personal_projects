"""API authentication and rate limiting for the payments platform.

Models the two REST API concerns the product-engineering role calls out
explicitly — authentication / authorization and rate limiting — in the
shape they take in a production service, without any real credential
store: keys are issued in-process for the demo and tests, and nothing
here talks to an identity provider.

Design:
- An API key carries a set of scopes: "read" (GET routes) and "write"
  (POST routes). A key with only "read" gets 403 on a write.
- Rate limiting is a per-key token bucket: `limit` requests per
  `window_seconds`, refilled continuously. A key over its budget gets
  429 with a `retry_after_seconds` hint.
- The clock is injectable so tests can advance time without sleeping.

Nothing here is a claim about a real auth system: keys are random
hex strings held in memory, there is no password hashing, no OAuth,
and no persistence. In production these keys would live in a secrets
manager and the bucket in Redis.
"""
from __future__ import annotations

import secrets
import time
from dataclasses import dataclass, field


class AuthError(Exception):
    """Base class carrying the HTTP status the API should return."""

    status = 401


class MissingKeyError(AuthError):
    status = 401

    def __init__(self) -> None:
        super().__init__("missing or malformed Authorization header; "
                         "send 'Bearer <api-key>'")


class UnknownKeyError(AuthError):
    status = 401

    def __init__(self) -> None:
        super().__init__("unknown api key")


class ForbiddenError(AuthError):
    status = 403

    def __init__(self, scope: str) -> None:
        super().__init__(f"api key lacks required scope: {scope}")


class RateLimitedError(AuthError):
    status = 429

    def __init__(self, retry_after_seconds: float) -> None:
        super().__init__("rate limit exceeded")
        self.retry_after_seconds = max(0.0, retry_after_seconds)


@dataclass
class ApiKey:
    key_id: str
    key: str
    scopes: frozenset
    # Token bucket state.
    limit: int
    window_seconds: float
    tokens: float = field(init=False)
    updated_at: float = field(init=False)

    def __post_init__(self) -> None:
        self.tokens = float(self.limit)
        self.updated_at = time.time()


class ApiKeyAuth:
    """In-memory API keys with scopes and per-key token-bucket limits."""

    def __init__(self, clock=time.time) -> None:
        self._keys: dict[str, ApiKey] = {}
        self._clock = clock

    def issue_key(self, key_id: str, scopes, limit: int = 100,
                  window_seconds: float = 60.0) -> ApiKey:
        """Create a key. `scopes` is e.g. {"read"} or {"read", "write"}."""
        key = ApiKey(key_id=key_id, key=secrets.token_hex(16),
                     scopes=frozenset(scopes), limit=limit,
                     window_seconds=window_seconds)
        key.tokens = float(limit)
        key.updated_at = self._clock()
        self._keys[key.key] = key
        return key

    def revoke_key(self, key: str) -> bool:
        return self._keys.pop(key, None) is not None

    def _parse_bearer(self, headers: dict | None) -> str:
        if not headers:
            raise MissingKeyError()
        auth = headers.get("Authorization") or headers.get("authorization")
        if not auth or not isinstance(auth, str):
            raise MissingKeyError()
        parts = auth.split()
        if len(parts) != 2 or parts[0].lower() != "bearer" or not parts[1]:
            raise MissingKeyError()
        return parts[1]

    def _refill(self, record: ApiKey) -> None:
        now = self._clock()
        elapsed = max(0.0, now - record.updated_at)
        rate = record.limit / record.window_seconds
        record.tokens = min(float(record.limit),
                            record.tokens + elapsed * rate)
        record.updated_at = now

    def authorize(self, headers: dict | None, scope: str) -> ApiKey:
        """Validate the key, check the scope, spend one rate-limit token.

        Raises MissingKeyError / UnknownKeyError (401), ForbiddenError
        (403), or RateLimitedError (429). Returns the key record.
        """
        raw = self._parse_bearer(headers)
        record = self._keys.get(raw)
        if record is None:
            raise UnknownKeyError()
        if scope not in record.scopes:
            raise ForbiddenError(scope)
        self._refill(record)
        if record.tokens < 1.0:
            wait = (1.0 - record.tokens) / (record.limit / record.window_seconds)
            raise RateLimitedError(wait)
        record.tokens -= 1.0
        return record

    def remaining(self, key: str) -> float | None:
        """Tokens left for a key (after refill), or None if unknown."""
        record = self._keys.get(key)
        if record is None:
            return None
        self._refill(record)
        return record.tokens
