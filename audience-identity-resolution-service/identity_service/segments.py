"""Audience segment definitions and evaluation.

A segment is a named rule over identity-profile fields::

    {
        "all": [
            {"field": "channels", "op": "contains", "value": "ctv"},
            {"field": "event_count", "op": ">=", "value": 3},
        ]
    }

Combinators are ``all`` (every condition must hold) and ``any`` (at
least one). Supported operators: ``==``, ``!=``, ``>=``, ``<=``, ``>``,
``<``, ``in`` (profile value is one of the rule values), and
``contains`` (a list-valued profile field holds the rule value).
Unknown fields or operators raise ValueError at definition time, so a
typo in a segment definition fails loudly instead of silently matching
nobody — the failure mode that quietly zeroes a campaign's reach.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List

from .profiles import IdentityProfile

PROFILE_FIELDS = (
    "cluster_id",
    "identifier_types",
    "event_count",
    "channels",
    "first_seen",
    "last_seen",
)
OPERATORS = ("==", "!=", ">=", "<=", ">", "<", "in", "contains")


@dataclass
class Condition:
    field: str
    op: str
    value: object

    def __post_init__(self) -> None:
        if self.field not in PROFILE_FIELDS:
            raise ValueError(f"unknown profile field: {self.field!r}")
        if self.op not in OPERATORS:
            raise ValueError(f"unknown operator: {self.op!r}")

    def matches(self, profile: IdentityProfile) -> bool:
        actual = getattr(profile, self.field)
        if self.op == "==":
            return actual == self.value
        if self.op == "!=":
            return actual != self.value
        if self.op == ">=":
            return actual >= self.value
        if self.op == "<=":
            return actual <= self.value
        if self.op == ">":
            return actual > self.value
        if self.op == "<":
            return actual < self.value
        if self.op == "in":
            return actual in self.value  # type: ignore[operator]
        if self.op == "contains":
            return self.value in actual  # type: ignore[operator]
        raise AssertionError(self.op)  # pragma: no cover


@dataclass
class Segment:
    name: str
    conditions: List[Condition]
    combinator: str = "all"

    def __post_init__(self) -> None:
        if self.combinator not in ("all", "any"):
            raise ValueError(f"unknown combinator: {self.combinator!r}")
        if not self.conditions:
            raise ValueError("a segment needs at least one condition")

    @classmethod
    def from_dict(cls, name: str, rule: dict) -> "Segment":
        if not isinstance(rule, dict) or len(rule) != 1:
            raise ValueError("a segment rule has exactly one combinator key")
        combinator, raw_conditions = next(iter(rule.items()))
        conditions = [
            Condition(field=c["field"], op=c["op"], value=c["value"])
            for c in raw_conditions
        ]
        return cls(name=name, conditions=conditions, combinator=combinator)

    def matches(self, profile: IdentityProfile) -> bool:
        results = [c.matches(profile) for c in self.conditions]
        return all(results) if self.combinator == "all" else any(results)


def evaluate_segments(
    profiles: Dict[str, IdentityProfile], segments: List[Segment]
) -> Dict[str, List[str]]:
    """Return {segment name: sorted cluster IDs that match}."""
    out: Dict[str, List[str]] = {}
    for segment in segments:
        out[segment.name] = sorted(
            cid for cid, profile in profiles.items() if segment.matches(profile)
        )
    return out
