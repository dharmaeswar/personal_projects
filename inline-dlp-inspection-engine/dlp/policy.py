"""Ordered policy rules: classification + direction -> enforcement action.

Rules are evaluated first-match, in order, like a firewall rule list.
Every decision names the rule that fired, so a blocked upload is
explainable in one line. Actions: ALLOW, REDACT, BLOCK, QUARANTINE,
LOG_ONLY.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

ACTIONS = ("ALLOW", "REDACT", "BLOCK", "QUARANTINE", "LOG_ONLY")
LABEL_RANK = {"public": 0, "internal": 1, "confidential": 2, "restricted": 3}


@dataclass(frozen=True)
class Rule:
    """One ordered policy rule."""

    name: str
    action: str
    min_label: str = "public"
    directions: tuple[str, ...] = ("upload", "download")
    detector_kinds: tuple[str, ...] = ()
    path_pattern: str = ""

    def __post_init__(self) -> None:
        if self.action not in ACTIONS:
            raise ValueError(f"unknown action {self.action!r}")
        if self.min_label not in LABEL_RANK:
            raise ValueError(f"unknown label {self.min_label!r}")
        if self.path_pattern:
            re.compile(self.path_pattern)

    def matches(self, *, label: str, direction: str,
                kinds: set[str], path: str) -> bool:
        if direction not in self.directions:
            return False
        if LABEL_RANK[label] < LABEL_RANK[self.min_label]:
            return False
        if self.detector_kinds and not (set(self.detector_kinds) & kinds):
            return False
        if self.path_pattern and not re.search(self.path_pattern, path):
            return False
        return True


@dataclass
class Decision:
    action: str
    rule_name: str
    reason: str
    redacted_body: str | None = None


DEFAULT_RULES: list[Rule] = [
    Rule("block-restricted-upload", "BLOCK", min_label="restricted",
         directions=("upload",)),
    Rule("block-secrets-any-direction", "BLOCK", min_label="internal",
         directions=("upload", "download"), detector_kinds=("secret",)),
    Rule("quarantine-restricted-download", "QUARANTINE",
         min_label="restricted", directions=("download",)),
    Rule("redact-confidential", "REDACT", min_label="confidential"),
    Rule("log-internal", "LOG_ONLY", min_label="internal"),
    Rule("allow-public", "ALLOW", min_label="public"),
]


@dataclass
class Policy:
    rules: list[Rule] = field(default_factory=lambda: list(DEFAULT_RULES))

    def evaluate(self, *, label: str, direction: str,
                 kinds: set[str], path: str) -> Decision:
        for rule in self.rules:
            if rule.matches(label=label, direction=direction,
                            kinds=kinds, path=path):
                return Decision(
                    action=rule.action, rule_name=rule.name,
                    reason=(f"rule '{rule.name}' matched: label={label}, "
                            f"direction={direction}, "
                            f"kinds={sorted(kinds) or 'none'}"))
        return Decision(action="ALLOW", rule_name="(no rule)",
                        reason="no rule matched; default allow")


def redact_body(body: str, findings) -> str:
    """Replace each finding's span with a typed placeholder."""
    out: list[str] = []
    cursor = 0
    for f in sorted(findings, key=lambda x: x.start):
        if f.start < cursor:
            continue
        out.append(body[cursor:f.start])
        out.append(f"[REDACTED:{f.kind}]")
        cursor = f.end
    out.append(body[cursor:])
    return "".join(out)
