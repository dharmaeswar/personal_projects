"""Conversational analytics assistant: turn a plain-language question into
a registered metric, with guardrails and an evaluation harness.

Mirrors the AI-powered analytics experience on the platform: a business
user asks a question, the assistant maps it to a metric defined once in
the registry, and answers from that definition. Guardrails: it refuses
uncertified metrics and any table flagged as containing PII. The
evaluation harness scores the assistant on a fixed set of questions so
quality is measured, not assumed.
"""

from __future__ import annotations

import re


class Assistant:
    """Rule-based natural-language-to-metric mapping over a registry."""

    def __init__(self, registry, catalog):
        self.registry = registry
        self.catalog = catalog

    def answer(self, question):
        """Returns a dict with status 'ok' or 'refused' and the reason.

        Matching is by metric name words appearing in the question; a
        grain word (daily/weekly/monthly) is picked up as a filter when
        present. Uncertified metrics and PII source tables are refused.
        """
        q = question.lower()
        grain = None
        grain_words = {"daily": "day", "weekly": "week",
                       "monthly": "month", "quarterly": "quarter"}
        for word, g in grain_words.items():
            if word in q:
                grain = g
                break
        for metric in self.registry._metrics.values():
            words = metric.name.lower().replace("_", " ").split()
            if all(w in q for w in words):
                if not metric.certified:
                    return {
                        "status": "refused",
                        "reason": "metric %s is not certified" % metric.name,
                    }
                for table in metric.source_tables:
                    try:
                        if self.catalog.get(table).contains_pii:
                            return {
                                "status": "refused",
                                "reason": "source table %s contains PII" % table,
                            }
                    except KeyError:
                        pass
                return {
                    "status": "ok",
                    "metric": metric.name,
                    "formula": metric.formula,
                    "grain": grain or metric.grain,
                    "owner": metric.owner,
                }
        return {"status": "refused", "reason": "no registered metric matches"}


def evaluate(assistant, cases):
    """Score the assistant on [(question, expected_metric_or_None)].

    A case passes when the assistant returns the expected metric, or
    refuses when the expected metric is None. Returns (passed, total,
    failures) where failures lists the questions that missed.
    """
    passed = 0
    failures = []
    for question, expected in cases:
        result = assistant.answer(question)
        got = result.get("metric") if result["status"] == "ok" else None
        if got == expected:
            passed += 1
        else:
            failures.append((question, expected, got))
    return passed, len(cases), failures
