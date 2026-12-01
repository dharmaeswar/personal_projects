"""Dual-routing migration: move live traffic to a new platform safely.

While Replicate migrates onto Workers AI, traffic is split between the
legacy platform and the new one. A fraction is shadowed — sent to the
new platform and compared, without serving its answer — before any
live traffic moves. On a new-platform error, the router falls back to
legacy so the customer never sees the failure. The compatibility
adapter translates the legacy request shape into the new platform's
shape, so existing customers need no change.
"""

from dataclasses import dataclass, field


@dataclass
class RouteDecision:
    target: str  # "legacy" or "workers-ai"
    shadowed: bool
    fallback: bool = False
    reason: str = ""


class CompatAdapter:
    """Translate a legacy Replicate request into the Workers AI shape."""

    # Fields the legacy API accepts that the new platform names differently.
    FIELD_MAP = {"input": "inputs", "model_version": "version"}

    @staticmethod
    def translate(request):
        translated = {}
        for key, value in request.items():
            translated[CompatAdapter.FIELD_MAP.get(key, key)] = value
        return translated

    @staticmethod
    def round_trip_ok(request):
        """True when translation keeps every field (renamed, not lost)."""
        translated = CompatAdapter.translate(request)
        expected = {CompatAdapter.FIELD_MAP.get(k, k) for k in request}
        return set(translated) == expected and len(translated) == len(request)


class DualRouter:
    """Split live traffic and shadow a fraction for comparison."""

    def __init__(self, workers_ai_fraction=0.0, shadow_fraction=0.0):
        if not 0.0 <= workers_ai_fraction <= 1.0:
            raise ValueError("workers_ai_fraction must be between 0 and 1")
        if not 0.0 <= shadow_fraction <= 1.0:
            raise ValueError("shadow_fraction must be between 0 and 1")
        self.workers_ai_fraction = workers_ai_fraction
        self.shadow_fraction = shadow_fraction
        self._counter = 0  # deterministic split, no randomness in routing
        self.fallbacks = 0
        self.shadow_mismatches = 0

    def route(self, request_id):
        """Deterministic split: every Nth request goes to Workers AI."""
        self._counter += 1
        if self.workers_ai_fraction <= 0.0:
            target = "legacy"
        elif self.workers_ai_fraction >= 1.0:
            target = "workers-ai"
        else:
            # e.g. 0.25 -> every 4th request goes to Workers AI.
            step = max(1, round(1.0 / self.workers_ai_fraction))
            target = "workers-ai" if self._counter % step == 0 else "legacy"
        shadowed = self.shadow_fraction > 0.0 and self._counter % max(
            1, round(1.0 / self.shadow_fraction)
        ) == 0
        return RouteDecision(target=target, shadowed=shadowed)

    def record_shadow_result(self, matched):
        """Log whether a shadowed response matched the legacy answer."""
        if not matched:
            self.shadow_mismatches += 1

    def on_workers_ai_error(self, decision):
        """Fall back to legacy after a new-platform error."""
        self.fallbacks += 1
        return RouteDecision(
            target="legacy",
            shadowed=False,
            fallback=True,
            reason="workers-ai error; fell back to legacy",
        )

    def promote(self, step=0.1):
        """Shift more traffic to Workers AI, capped at 100%."""
        self.workers_ai_fraction = min(1.0, self.workers_ai_fraction + step)
