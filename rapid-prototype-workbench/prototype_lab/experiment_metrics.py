"""Hypothesis experiments: funnel metrics, guardrails, kill-or-scale.

Added Dec 10, 2026 for the Affirm Zero To One Labs (ZT1) Software
Engineer II, Fullstack role: hypothesis-driven experiments that
prototype quickly, generate real signals, and drive explicit
"kill or scale" decisions, plus creating/monitoring metrics and
escalating for on-call.

A prototype experiment has two variants (control, treatment). Each
exposure event records whether the user converted and whether the
request errored. From those events this module computes, per variant,
exposures, conversions, conversion rate and error rate; the relative
conversion lift of treatment over control; guardrail checks (error
rate must stay under a cap, conversion must not regress beyond a
floor); an alert level for on-call (ok / warn / page); and a plain
kill / scale / keep_testing decision that a team can argue about:

- a breached error guardrail pages and kills, whatever conversion says;
- fewer than MIN_EXPOSURES per variant is not a signal: keep testing;
- lift >= SCALE_LIFT with guardrails green: scale;
- lift <= KILL_LIFT with enough exposures: kill;
- anything in between: keep testing (change one thing, re-measure).

All data is synthetic and in memory. No network, no model calls.
"""

from __future__ import annotations

MIN_EXPOSURES = 100
SCALE_LIFT = 0.10        # +10% relative conversion lift to scale
KILL_LIFT = -0.05        # -5% or worse with enough data: kill
MAX_ERROR_RATE = 0.02    # guardrail: 2% errors pages on-call
WARN_ERROR_RATE = 0.01   # half the guardrail: warn before it pages

VARIANTS = ("control", "treatment")


class Experiment:
    """One hypothesis experiment over a prototype, two variants."""

    def __init__(self, slug, hypothesis, min_exposures=MIN_EXPOSURES,
                 max_error_rate=MAX_ERROR_RATE):
        if not slug or not str(slug).strip():
            raise ValueError("experiment needs a slug")
        if not hypothesis or not str(hypothesis).strip():
            raise ValueError("experiment needs a hypothesis")
        if min_exposures < 1:
            raise ValueError("min_exposures must be positive")
        if not 0 < max_error_rate <= 1:
            raise ValueError("max_error_rate must be in (0, 1]")
        self.slug = slug
        self.hypothesis = hypothesis
        self.min_exposures = min_exposures
        self.max_error_rate = max_error_rate
        self._events = {v: [] for v in VARIANTS}

    def record(self, variant, converted=False, errored=False):
        """Record one exposure. Errored exposures never convert."""
        if variant not in VARIANTS:
            raise ValueError(f"unknown variant {variant!r}")
        if errored and converted:
            raise ValueError("an errored exposure cannot convert")
        self._events[variant].append((bool(converted), bool(errored)))

    def record_many(self, variant, exposures, conversions=0, errors=0):
        """Bulk-record seeded counts (demo/tests); validates bounds."""
        if exposures < 0 or conversions < 0 or errors < 0:
            raise ValueError("counts cannot be negative")
        if conversions + errors > exposures:
            raise ValueError("conversions + errors cannot exceed exposures")
        for _ in range(conversions):
            self.record(variant, converted=True)
        for _ in range(errors):
            self.record(variant, errored=True)
        for _ in range(exposures - conversions - errors):
            self.record(variant)

    def variant_metrics(self, variant):
        if variant not in VARIANTS:
            raise ValueError(f"unknown variant {variant!r}")
        events = self._events[variant]
        exposures = len(events)
        conversions = sum(1 for c, _ in events if c)
        errors = sum(1 for _, e in events if e)
        return {
            "variant": variant,
            "exposures": exposures,
            "conversions": conversions,
            "errors": errors,
            "conversion_rate": round(conversions / exposures, 4) if exposures else 0.0,
            "error_rate": round(errors / exposures, 4) if exposures else 0.0,
        }

    def metrics(self):
        control = self.variant_metrics("control")
        treatment = self.variant_metrics("treatment")
        base = control["conversion_rate"]
        lift = (round((treatment["conversion_rate"] - base) / base, 4)
                if base > 0 else None)
        return {
            "slug": self.slug,
            "hypothesis": self.hypothesis,
            "control": control,
            "treatment": treatment,
            "relative_lift": lift,
            "guardrails": self.guardrails(),
            "alert_level": self.alert_level(),
        }

    def guardrails(self):
        """Named guardrail checks; every breach carries a plain reason."""
        checks = []
        for variant in VARIANTS:
            m = self.variant_metrics(variant)
            breached = m["exposures"] > 0 and m["error_rate"] > self.max_error_rate
            checks.append({
                "name": f"{variant}_error_rate",
                "ok": not breached,
                "value": m["error_rate"],
                "limit": self.max_error_rate,
                "reason": (f"{variant} error rate {m['error_rate']:.2%} exceeds "
                           f"{self.max_error_rate:.2%} guardrail" if breached
                           else f"{variant} error rate within guardrail"),
            })
        return checks

    def alert_level(self):
        """On-call escalation: page on breach, warn near it, else ok."""
        worst = max(self.variant_metrics(v)["error_rate"] for v in VARIANTS)
        if worst > self.max_error_rate:
            return "page"
        if worst > WARN_ERROR_RATE:
            return "warn"
        return "ok"

    def decide(self):
        """Return (decision, reason): kill, scale, or keep_testing."""
        m = self.metrics()
        breached = [g for g in m["guardrails"] if not g["ok"]]
        if breached:
            return ("kill", "guardrail breached — " + breached[0]["reason"]
                    + "; stop the experiment and page on-call")
        smallest = min(m["control"]["exposures"], m["treatment"]["exposures"])
        if smallest < self.min_exposures:
            return ("keep_testing",
                    f"only {smallest} exposures in the smaller variant "
                    f"(need {self.min_exposures}) — no real signal yet")
        lift = m["relative_lift"]
        if lift is None:
            return ("keep_testing",
                    "control converted nobody — no baseline to judge lift against")
        if lift >= SCALE_LIFT:
            return ("scale",
                    f"treatment lift {lift:+.1%} over control with guardrails "
                    "green — scale it")
        if lift <= KILL_LIFT:
            return ("kill",
                    f"treatment lift {lift:+.1%} over control — the idea is "
                    "hurting conversion, kill it")
        return ("keep_testing",
                f"treatment lift {lift:+.1%} is inconclusive — change one "
                "thing and re-measure")
