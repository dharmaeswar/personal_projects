"""Versioned Ads API contracts, idempotent writes and microservice orchestration.

The Reddit Software Engineer posting (Greenhouse 8460679, Ads products)
is written in PERM form: the special skill requirements are Distributed
Systems Architecture, High-Concurrency Backend Development, Microservices
Design & Orchestration, Relational & NoSQL Data Modeling, Event-Driven
Architecture (Messaging), Cloud Infrastructure Management, System
Scalability & Performance Tuning, Containerization & Deployment
Automation, API Design & Contract Management, and Big Data Processing &
ETL Pipelines. This module covers the API-design, high-concurrency and
microservice-orchestration parts that the pipeline, serving and
streaming modules do not:

- **API contracts** — ``ContractRegistry`` holds versioned endpoint
  contracts (request/response schemas). ``check_compat`` proves a new
  version is backwards compatible: it may add optional fields, but it
  may not drop a required field or change the type of an existing one.
- **Idempotent writes** — ``IdempotencyStore`` records the result of a
  create call under a client-supplied key, so a retried request (the
  normal shape of at-least-once delivery) returns the stored result
  instead of creating a duplicate ad. Reusing a key with a different
  payload is a conflict, not a silent overwrite.
- **Rate limiting** — ``RateLimiter`` is a per-client token bucket, the
  performance-tuning guard in front of a high-concurrency backend.
  The clock is injected so tests are deterministic.
- **Circuit breaker** — ``CircuitBreaker`` trips open after N consecutive
  failures and half-opens after a cooldown, so one flaky downstream
  service cannot cascade through the ads backend.
- **Saga orchestration** — ``create_campaign_saga`` runs a campaign
  create across three services (ads, budget, targeting) as a saga: each
  step has a compensating action, and the first failure runs the
  compensations in reverse order so no partial campaign is left behind.

Honest limits: everything here is in-memory, single-process, standard
library only. The registry is a dict, not a schema registry service;
the token bucket and circuit breaker model the logic, not production
rate limiting or resilience libraries; the saga models the
compensate-on-failure pattern, not a distributed transaction. There is
no HTTP server, no Go/Scala/Thrift, and no real AWS service behind it.
"""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field


class ApiError(ValueError):
    """Raised when a contract, request, idempotency key or saga step is invalid."""


# --- API contracts ---------------------------------------------------------

@dataclass
class EndpointContract:
    """One versioned endpoint contract.

    ``request`` maps field name -> (python type, required?). ``response``
    maps field name -> python type. Types are checked with isinstance.
    """

    endpoint: str
    version: str
    request: dict
    response: dict


class ContractRegistry:
    """Versioned endpoint contracts with backwards-compat checks."""

    def __init__(self) -> None:
        self._contracts: dict[tuple[str, str], EndpointContract] = {}

    def register(self, contract: EndpointContract) -> EndpointContract:
        key = (contract.endpoint, contract.version)
        if key in self._contracts:
            raise ApiError(f"contract already registered: {contract.endpoint} {contract.version}")
        if not contract.request or not contract.response:
            raise ApiError("contract needs non-empty request and response schemas")
        self._contracts[key] = contract
        return contract

    def get(self, endpoint: str, version: str) -> EndpointContract:
        try:
            return self._contracts[(endpoint, version)]
        except KeyError:
            raise ApiError(f"no contract for {endpoint} {version}") from None

    def versions(self, endpoint: str) -> list[str]:
        return sorted(v for (e, v) in self._contracts if e == endpoint)

    def validate_request(self, endpoint: str, version: str, payload: dict) -> dict:
        """Check a payload against the contract; returns the payload unchanged."""
        contract = self.get(endpoint, version)
        for name, (expected, required) in contract.request.items():
            if name not in payload:
                if required:
                    raise ApiError(f"missing required field: {name!r}")
                continue
            if not isinstance(payload[name], expected):
                raise ApiError(
                    f"field {name!r} must be {expected.__name__}, "
                    f"got {type(payload[name]).__name__}"
                )
        unknown = sorted(set(payload) - set(contract.request))
        if unknown:
            raise ApiError(f"unknown fields: {', '.join(unknown)}")
        return payload

    def check_compat(self, endpoint: str, old_version: str, new_version: str) -> list[str]:
        """Prove ``new_version`` is backwards compatible with ``old_version``.

        Returns the list of added fields (empty when nothing was added).
        Raises ApiError when a required field was dropped, a field type
        changed, or a previously optional field became required.
        """
        old = self.get(endpoint, old_version)
        new = self.get(endpoint, new_version)
        for name, (old_type, old_required) in old.request.items():
            if name not in new.request:
                raise ApiError(f"breaking change: field {name!r} removed in {new_version}")
            new_type, new_required = new.request[name]
            if new_type is not old_type:
                raise ApiError(
                    f"breaking change: field {name!r} type changed "
                    f"{old_type.__name__} -> {new_type.__name__}"
                )
            if old_required is False and new_required is True:
                raise ApiError(f"breaking change: field {name!r} became required in {new_version}")
        added = sorted(set(new.request) - set(old.request))
        return added


# --- Idempotent writes ------------------------------------------------------

@dataclass
class IdempotencyStore:
    """Thread-safe store of create-call results keyed by client key."""

    _results: dict = field(default_factory=dict)
    _lock: threading.Lock = field(default_factory=threading.Lock)

    def create_once(self, key: str, payload: dict, create_fn) -> dict:
        """Run ``create_fn(payload)`` once per key; retries return the stored result.

        A second call with the same key but a different payload raises
        ApiError (key conflict) instead of creating a duplicate.
        """
        if not key:
            raise ApiError("idempotency key must be non-empty")
        with self._lock:
            if key in self._results:
                stored_payload, stored_result = self._results[key]
                if stored_payload != payload:
                    raise ApiError(f"idempotency key conflict: {key!r} used with a different payload")
                return dict(stored_result)
            result = create_fn(payload)
            self._results[key] = (dict(payload), dict(result))
            return dict(result)


# --- Rate limiting ----------------------------------------------------------

@dataclass
class RateLimiter:
    """Per-client token bucket. ``now_fn`` is injected for deterministic tests."""

    capacity: int
    refill_per_second: float
    now_fn: object = time.monotonic
    _tokens: dict = field(default_factory=dict)
    _updated: dict = field(default_factory=dict)
    _lock: threading.Lock = field(default_factory=threading.Lock)

    def allow(self, client: str, *, cost: int = 1) -> bool:
        """Spend ``cost`` tokens for ``client``; False when the bucket is empty."""
        if cost <= 0:
            raise ApiError("cost must be positive")
        if cost > self.capacity:
            raise ApiError(f"cost {cost} exceeds bucket capacity {self.capacity}")
        now = self.now_fn()
        with self._lock:
            tokens = self._tokens.get(client, float(self.capacity))
            last = self._updated.get(client, now)
            tokens = min(float(self.capacity), tokens + (now - last) * self.refill_per_second)
            if tokens < cost:
                self._tokens[client] = tokens
                self._updated[client] = now
                return False
            self._tokens[client] = tokens - cost
            self._updated[client] = now
            return True


# --- Circuit breaker ---------------------------------------------------------

@dataclass
class CircuitBreaker:
    """Closed -> open after N failures -> half-open after a cooldown.

    ``now_fn`` is injected for deterministic tests. In half-open state
    one probe call is allowed; success closes the breaker, failure
    re-opens it.
    """

    failure_threshold: int = 3
    cooldown_seconds: float = 30.0
    now_fn: object = time.monotonic
    _failures: int = 0
    _opened_at: float | None = None
    _half_open_probe: bool = False
    _lock: threading.Lock = field(default_factory=threading.Lock)

    @property
    def state(self) -> str:
        if self._opened_at is None:
            return "closed"
        if self.now_fn() - self._opened_at >= self.cooldown_seconds:
            return "half-open"
        return "open"

    def call(self, fn, *args, **kwargs):
        """Run ``fn`` under the breaker; raises ApiError while open."""
        with self._lock:
            state = self.state
            if state == "open":
                raise ApiError("circuit breaker is open")
            if state == "half-open" and self._half_open_probe:
                raise ApiError("circuit breaker is half-open: probe already in flight")
            if state == "half-open":
                self._half_open_probe = True
        try:
            result = fn(*args, **kwargs)
        except Exception:
            with self._lock:
                self._failures += 1
                self._half_open_probe = False
                if self._failures >= self.failure_threshold:
                    self._opened_at = self.now_fn()
            raise
        with self._lock:
            self._failures = 0
            self._opened_at = None
            self._half_open_probe = False
        return result


# --- Saga orchestration -------------------------------------------------------

@dataclass
class SagaStep:
    """One microservice step: ``run`` does the work, ``compensate`` undoes it."""

    service: str
    run: object
    compensate: object


def create_campaign_saga(steps: list[SagaStep]) -> dict:
    """Run campaign creation across services; compensate in reverse on failure.

    Returns ``{"status": "committed", "steps": [...]}`` on success, or
    ``{"status": "compensated", "failed_step": <service>,
    "compensated": [...]}`` when a step fails. A compensation that itself
    fails is recorded, not hidden: its service is listed under
    ``"compensation_failures"``.
    """
    if not steps:
        raise ApiError("saga needs at least one step")
    done: list[SagaStep] = []
    for step in steps:
        try:
            step.run()
        except Exception as exc:
            compensated: list[str] = []
            comp_failures: list[str] = []
            for prior in reversed(done):
                try:
                    prior.compensate()
                    compensated.append(prior.service)
                except Exception:
                    comp_failures.append(prior.service)
            result: dict = {
                "status": "compensated",
                "failed_step": step.service,
                "error": str(exc),
                "compensated": compensated,
            }
            if comp_failures:
                result["compensation_failures"] = comp_failures
            return result
        done.append(step)
    return {"status": "committed", "steps": [s.service for s in done]}
