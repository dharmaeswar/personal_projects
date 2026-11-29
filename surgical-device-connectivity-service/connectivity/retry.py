"""Retry with exponential backoff and failover across service endpoints.

Field devices sit on unreliable hospital networks, so every outbound
call from a device (and every service-to-service call) retries transient
failures with backoff and jitter, and fails over to the next endpoint
when one is unreachable. Retries are only safe because ingestion is
idempotent (see ``store.ingest_telemetry``).
"""
import random
import time


class RetryExhausted(Exception):
    """Raised when every attempt (and every endpoint) has failed."""


def retry_call(fn, attempts=3, base_delay=0.1, max_delay=5.0,
               retry_on=(ConnectionError, TimeoutError), sleep=time.sleep,
               rand=random.random):
    """Call ``fn`` with exponential backoff + jitter on transient errors.

    Returns the first successful result. Raises the last error after
    ``attempts`` tries (wrapped in ``RetryExhausted`` only by callers
    that need to distinguish it).
    """
    last_error = None
    for attempt in range(attempts):
        try:
            return fn()
        except retry_on as exc:
            last_error = exc
            if attempt == attempts - 1:
                raise
            delay = min(max_delay, base_delay * (2 ** attempt)) * (0.5 + rand())
            sleep(delay)
    raise last_error  # pragma: no cover - loop always returns or raises


class FailoverClient:
    """Try endpoints in order; on connection failure move to the next one.

    Each endpoint is a callable returning a result (or raising). The
    first endpoint that answers wins; a failed endpoint is skipped for
    the rest of this call only — the next call starts from the top again,
    so a recovered primary is used as soon as it is healthy.
    """

    def __init__(self, endpoints, attempts_per_endpoint=2):
        self.endpoints = list(endpoints)
        self.attempts_per_endpoint = attempts_per_endpoint
        self.last_endpoint_used = None

    def call(self, fn_name, *args, **kwargs):
        errors = []
        for index, endpoint in enumerate(self.endpoints):
            fn = getattr(endpoint, fn_name)
            for _ in range(self.attempts_per_endpoint):
                try:
                    result = fn(*args, **kwargs)
                    self.last_endpoint_used = index
                    return result
                except (ConnectionError, TimeoutError) as exc:
                    errors.append(exc)
                    continue
        raise RetryExhausted(
            "all %d endpoints failed: %s" % (len(self.endpoints), errors[-1])
        )
