"""Document classification: label a document from title + extracted signals.

Before a document enters the extraction pipeline the platform needs to
know what kind of document it is — an invoice, an earnings release, a
regulatory filing, or a research note — because each type feeds different
downstream workflows (spend management vs. financials vs. compliance).

Classification uses only observable signals: title patterns, the fields
extraction already recovered, and table contents. It never claims a label
it cannot support: when no signal clears the threshold the document is
returned as "unclassified" with its weak signals listed, so a reviewer
(or a future model) can decide instead of the pipeline guessing.
"""

from __future__ import annotations

import re

LABELS = ("invoice", "earnings_release", "regulatory_filing",
          "research_note", "unclassified")

# (label, pattern, weight): title patterns, strongest first.
_TITLE_RULES = [
    ("invoice", re.compile(r"\binvoice\b", re.I), 0.90),
    ("regulatory_filing", re.compile(r"\bform\s+10-[kq]\b", re.I), 0.90),
    ("regulatory_filing", re.compile(r"\bform\s+[0-9]+-[a-z]\b", re.I), 0.80),
    ("earnings_release", re.compile(r"\breports?\b.*\bresults\b", re.I), 0.85),
    ("earnings_release", re.compile(r"\bannounces?\b.*\bearnings\b", re.I), 0.85),
    ("earnings_release", re.compile(r"\bquarterly\b.*\bresults\b", re.I), 0.80),
    ("research_note", re.compile(r"\bsector note\b", re.I), 0.85),
    ("research_note", re.compile(r"\bresearch note\b", re.I), 0.85),
    ("research_note", re.compile(r"\bnote:\b", re.I), 0.70),
]

_THRESHOLD = 0.50


class Classification:
    def __init__(self, label, confidence, signals):
        self.label = label
        self.confidence = confidence
        self.signals = signals

    def to_dict(self):
        return {"label": self.label,
                "confidence": round(self.confidence, 3),
                "signals": list(self.signals)}


def _field_signals(fields):
    """Supporting signals from already-extracted fields (dict or None)."""
    signals = []
    if not fields:
        return signals
    names = set(fields)
    if "eps" in names and "revenue" in names:
        signals.append(("earnings_release", 0.15,
                        "money fields present (revenue + EPS)"))
        signals.append(("regulatory_filing", 0.10,
                        "money fields present (revenue + EPS)"))
    if "revenue" in names and "eps" not in names:
        signals.append(("invoice", 0.15, "single amount field, no EPS"))
    return signals


def classify_document(document, fields=None):
    """Classify one document. Returns a Classification."""
    title = document.title or ""
    scores = {}
    signals = []
    for label, pattern, weight in _TITLE_RULES:
        if pattern.search(title):
            scores[label] = max(scores.get(label, 0.0), weight)
            signals.append(f"title matches {label} pattern "
                           f"'{pattern.pattern}' ({weight})")
    for label, weight, reason in _field_signals(fields):
        scores[label] = scores.get(label, 0.0) + weight
        signals.append(f"field signal for {label}: {reason} (+{weight})")
    if not scores:
        return Classification("unclassified", 0.0,
                              ["no title or field signal matched"])
    label = max(scores, key=lambda k: (scores[k], k))
    confidence = min(0.98, scores[label])
    if confidence < _THRESHOLD:
        return Classification("unclassified", round(confidence, 3), signals)
    return Classification(label, round(confidence, 3), signals)
