"""Payload classification for secure-by-design agent tool calls.

The Agent Engine JD calls for "permission architectures, payload
classifiers, and other methods to implement secure-by-design agentic
capabilities". The governance layer already decides *who* may call a
tool; this module decides whether *what* the agent is sending is safe
to send. A payload is classified deterministically, with no model call:

- "block": destructive actions (delete/drop/truncate) and payloads
  addressed to an external host that is not on the allowlist.
- "needs_approval": payloads that look like they carry personal data
  (email addresses, SSN-shaped numbers, card-shaped numbers) or that
  are oversized. A human (or an approved flag) must confirm first.
- "allow": everything else.

`PayloadGate` sits in front of a `ToolRegistry`: a blocked payload
never reaches the tool, and a needs-approval payload reaches it only
when the caller passes `approved=True`. Every gate decision is logged.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Set

from .governance import TenantContext, ToolRegistry

_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_SSN_RE = re.compile(r"\b\d{3}-\d{2}-\d{4}\b")
_CARD_RE = re.compile(r"\b\d{4}[- ]\d{4}[- ]\d{4}[- ]\d{4}\b")
_URL_RE = re.compile(r"https?://([A-Za-z0-9.-]+)")

DESTRUCTIVE_ACTIONS = {"delete", "drop", "truncate", "remove", "destroy"}
MAX_PAYLOAD_CHARS = 10_000


@dataclass
class PayloadVerdict:
    verdict: str  # "allow" | "needs_approval" | "block"
    reasons: List[str] = field(default_factory=list)

    @property
    def blocked(self) -> bool:
        return self.verdict == "block"

    @property
    def needs_approval(self) -> bool:
        return self.verdict == "needs_approval"


def classify_payload(payload: Dict[str, object],
                     allowed_hosts: Optional[Set[str]] = None) -> PayloadVerdict:
    """Classify one tool-call payload. Deterministic, no model call."""
    allowed_hosts = allowed_hosts or set()
    reasons: List[str] = []
    verdict = "allow"

    action = str(payload.get("action", "")).strip().lower()
    if action in DESTRUCTIVE_ACTIONS:
        return PayloadVerdict("block", [f"destructive action: {action}"])

    text = json.dumps(payload, default=str, sort_keys=True)
    if _EMAIL_RE.search(text):
        reasons.append("contains an email address")
        verdict = "needs_approval"
    if _SSN_RE.search(text):
        reasons.append("contains an SSN-shaped number")
        verdict = "needs_approval"
    if _CARD_RE.search(text):
        reasons.append("contains a card-shaped number")
        verdict = "needs_approval"
    for host in _URL_RE.findall(text):
        if host.lower() not in {h.lower() for h in allowed_hosts}:
            return PayloadVerdict(
                "block", [f"external destination not allowlisted: {host}"])
    if len(text) > MAX_PAYLOAD_CHARS:
        reasons.append(f"oversized payload: {len(text)} chars")
        verdict = "needs_approval"
    return PayloadVerdict(verdict, reasons)


class PayloadGate:
    """A ToolRegistry wrapper that classifies payloads before dispatch."""

    def __init__(self, registry: ToolRegistry,
                 allowed_hosts: Optional[Set[str]] = None):
        self.registry = registry
        self.allowed_hosts = allowed_hosts or set()
        self.decisions: List[Dict[str, object]] = []

    def call(self, tool_name: str, ctx: TenantContext,
             resource_tenant: str, approved: bool = False,
             **kwargs) -> object:
        verdict = classify_payload(kwargs, allowed_hosts=self.allowed_hosts)
        self.decisions.append({
            "tool": tool_name, "principal": ctx.principal,
            "verdict": verdict.verdict, "reasons": list(verdict.reasons),
        })
        if verdict.blocked:
            raise PermissionError(
                f"payload blocked for tool {tool_name}: "
                f"{'; '.join(verdict.reasons)}")
        if verdict.needs_approval and not approved:
            raise PermissionError(
                f"payload for tool {tool_name} needs approval: "
                f"{'; '.join(verdict.reasons)}")
        return self.registry.call(tool_name, ctx, resource_tenant, **kwargs)
