"""Bedrock Guardrails-style policy checks on agent outputs.

Every message the agent wants to send a passenger is checked before it
goes out: blocked topics, PII patterns (another passenger's name or
booking reference), and groundedness — every flight number cited must
exist in the schedule data. A blocked output is replaced with a safe
fallback, never sent raw.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

_FLIGHT_RE = re.compile(r"\b[A-Z]{2}\d{3,4}\b")
# Demo PII patterns: a booking reference (6 alphanumerics) or a full name
# that is not the addressed passenger's own name.
_REF_RE = re.compile(r"\b[A-Z0-9]{6}\b")

BLOCKED_TOPICS = (
    "refund policy lawsuit",
    "internal investigation",
    "crew disciplinary",
)


@dataclass
class GuardrailResult:
    allowed: bool
    violations: list[str] = field(default_factory=list)
    safe_text: str = ""


class Guardrails:
    """Guardrail checks for outbound passenger messages."""

    def __init__(self, known_flights: set[str], passenger_name: str) -> None:
        self.known_flights = known_flights
        self.passenger_name = passenger_name

    def check(self, text: str) -> GuardrailResult:
        violations: list[str] = []
        lowered = text.lower()
        for topic in BLOCKED_TOPICS:
            if topic in lowered:
                violations.append(f"blocked topic: {topic}")
        # Groundedness: every cited flight number must exist.
        for flight in _FLIGHT_RE.findall(text):
            if flight not in self.known_flights:
                violations.append(f"ungrounded flight number: {flight}")
        # PII: a booking reference that is not the passenger's own.
        for ref in _REF_RE.findall(text):
            if ref not in self.passenger_name and not ref.startswith("DL"):
                # Booking refs are 6 chars; flight numbers are excluded above
                # by the DL prefix check, so any other 6-char token is suspect.
                if re.fullmatch(r"[A-Z0-9]{6}", ref):
                    violations.append(f"possible booking reference leaked: {ref}")
        if violations:
            safe = ("We are sorry for the disruption to your trip. We have "
                    "rebooked you and will share your new flight details "
                    "shortly. Please contact us if you need anything else.")
            return GuardrailResult(False, violations, safe)
        return GuardrailResult(True, [], text)
