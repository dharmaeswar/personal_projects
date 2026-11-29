"""Simulated LLM translation API client.

Mirrors calling an external/internal LLM API for translation at scale:
- token-bucket rate limiting (max requests/second),
- bounded retries with exponential backoff on transient failures,
- batching of requests to amortize round trips.

The "model" is a deterministic lexicon lookup (see config), so runs are
reproducible; the client mechanics — rate limit, retry, batching — are
the real behavior being demonstrated. A caller-supplied ``fail_first``
set lets tests exercise the retry path deterministically.
"""

from __future__ import annotations

import time

from .config import TRANSLATION_LEXICON, Language


class RateLimitExceeded(Exception):
    """Raised when the token bucket is empty."""


class TransientApiError(Exception):
    """Simulated transient failure (5xx / timeout) from the LLM API."""


class TokenBucket:
    """Simple token-bucket rate limiter."""

    def __init__(self, rate_per_second: int):
        self.rate = max(rate_per_second, 1)
        self.tokens = float(self.rate)
        self.last_refill = time.monotonic()

    def acquire(self) -> None:
        now = time.monotonic()
        self.tokens = min(float(self.rate), self.tokens + (now - self.last_refill) * self.rate)
        self.last_refill = now
        if self.tokens < 1:
            raise RateLimitExceeded("LLM API rate limit exceeded")
        self.tokens -= 1


    def time_until_token(self) -> float:
        """Seconds until at least one token is available (0 if now)."""
        now = time.monotonic()
        self.tokens = min(float(self.rate), self.tokens + (now - self.last_refill) * self.rate)
        self.last_refill = now
        if self.tokens >= 1:
            return 0.0
        return (1 - self.tokens) / self.rate


class LlmTranslationClient:
    def __init__(
        self,
        max_requests_per_second: int = 10,
        max_retries: int = 3,
        fail_first: set[str] | None = None,
    ):
        self.bucket = TokenBucket(max_requests_per_second)
        self.max_retries = max_retries
        self.fail_first = set(fail_first or set())
        self._failed_once: set[str] = set()
        self.calls = 0
        self.retries = 0

    def translate(self, text: str, source: Language, target: Language) -> str:
        """Translate one text, retrying transient failures."""
        last_error: Exception | None = None
        for attempt in range(self.max_retries + 1):
            # Wait for a token if rate-limited; this is backoff on a 429,
            # not a retry, so it does not consume an attempt.
            while True:
                try:
                    self.bucket.acquire()
                    break
                except RateLimitExceeded:
                    time.sleep(self.bucket.time_until_token() + 0.01)
            try:
                return self._call_once(text, source, target)
            except TransientApiError as exc:
                last_error = exc
                self.retries += 1
                if attempt == self.max_retries:
                    raise
                time.sleep(0.01 * (2**attempt))  # backoff, capped by test speed
        raise last_error  # pragma: no cover - loop always raises or returns

    def _call_once(self, text: str, source: Language, target: Language) -> str:
        self.calls += 1
        key = f"{source.value}->{target.value}:{text}"
        if key in self.fail_first and key not in self._failed_once:
            self._failed_once.add(key)
            raise TransientApiError("simulated 503 from LLM API")
        if source == target:
            return text
        lexicon = TRANSLATION_LEXICON.get(target.value, {})
        translated = [lexicon.get(tok.lower().strip(".,!?"), tok) for tok in text.split()]
        return " ".join(translated)

    def translate_batch(self, texts: list[str], source: Language, target: Language) -> list[str]:
        """Batch translation: one logical batch, individual calls inside."""
        return [self.translate(t, source, target) for t in texts]
