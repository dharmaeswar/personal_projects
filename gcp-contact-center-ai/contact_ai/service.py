"""Conversation service — the request path a Cloud Run service exposes.

One turn: route the utterance (intent router), enforce authentication for
protected intents, run or continue the workflow, and record structured logs,
latency metrics, and a BigQuery analytics row. Low-confidence utterances and
explicit agent requests escalate to a human with the conversation context.
"""

from __future__ import annotations

import time
import uuid
from dataclasses import dataclass, field

from . import auth as auth_mod
from . import gcp as gcp_mod
from .enterprise import EnterpriseClient
from .gcp import BigQuerySink, CloudLogger, Metrics, AnalyticsRow
from .intents import classify
from .orchestration import FLOW_BUILDERS

# Intents that may only run after the caller has authenticated.
PROTECTED_INTENTS = {"claims_status", "billing", "appointment", "id_card",
                     "pharmacy"}
AGENT_WORDS = {"agent", "representative", "human", "person", "operator"}


@dataclass
class TurnResult:
    reply: str
    intent: str
    confidence: float
    escalated: bool
    authenticated: bool
    trace_id: str
    flow: str | None = None


class ContactCenterService:
    """Stateless per-turn handler; sessions and flows live in memory."""

    def __init__(self, enterprise: EnterpriseClient | None = None,
                 auth_service: auth_mod.AuthService | None = None,
                 logger: CloudLogger | None = None,
                 metrics: Metrics | None = None,
                 analytics: BigQuerySink | None = None,
                 role: str = "roles/contactcenter.member") -> None:
        self.enterprise = enterprise or EnterpriseClient()
        self.auth = auth_service or auth_mod.AuthService()
        self.logger = logger or CloudLogger()
        self.metrics = metrics or Metrics()
        self.analytics = analytics or BigQuerySink()
        self.role = role
        self._flows: dict[str, object] = {}  # session token -> active Flow

    def handle_turn(self, text: str, session_token: str | None = None) -> TurnResult:
        start = time.monotonic()
        trace_id = uuid.uuid4().hex[:16]
        session = None
        if session_token:
            try:
                session = self.auth.verify_session(session_token)
            except auth_mod.AuthError:
                session = None
        try:
            result = self._route(text, session, trace_id)
        except Exception as exc:  # never leak a stack trace to the caller
            self.logger.log("ERROR", f"turn failed: {exc}", trace_id)
            result = TurnResult(
                reply="Something went wrong on our side. Please try again, "
                      "or say 'agent' to speak with someone.",
                intent="error", confidence=0.0, escalated=True,
                authenticated=session is not None, trace_id=trace_id)
        latency_ms = round((time.monotonic() - start) * 1000, 2)
        self.metrics.record_latency("turn_latency", latency_ms)
        self.metrics.increment(f"intent.{result.intent}")
        if result.escalated:
            self.metrics.increment("escalations")
        self.analytics.insert(AnalyticsRow(
            trace_id=trace_id, intent=result.intent,
            confidence=result.confidence, authenticated=session is not None,
            escalated=result.escalated, latency_ms=latency_ms))
        return result

    def _route(self, text: str, session, trace_id: str) -> TurnResult:
        lowered = text.strip().lower()
        if any(word in lowered.split() for word in AGENT_WORDS):
            self.logger.log("INFO", "member requested a human agent", trace_id)
            return TurnResult(
                reply="Of course — connecting you with a representative. "
                      "They will see this conversation so you will not need "
                      "to repeat yourself.",
                intent="handoff", confidence=1.0, escalated=True,
                authenticated=session is not None, trace_id=trace_id)

        # An active workflow owns the next turn until it finishes.
        if session is not None and session.token in self._flows:
            flow = self._flows[session.token]
            reply, finished = flow.advance(
                text, self.enterprise, session.member_id)
            if finished:
                del self._flows[session.token]
            return TurnResult(reply=reply, intent=flow.name, confidence=1.0,
                              escalated=False, authenticated=True,
                              trace_id=trace_id, flow=flow.name)

        routed = classify(text)
        self.logger.log("INFO", f"routed to {routed.intent} "
                        f"({routed.confidence})", trace_id,
                        intent=routed.intent)
        if routed.intent == "fallback":
            return TurnResult(
                reply="I am not sure I understood. I can help with claim "
                      "status, billing, coverage, appointments, your ID card, "
                      "or prescriptions — or say 'agent' to speak with "
                      "someone.",
                intent="fallback", confidence=routed.confidence,
                escalated=True, authenticated=session is not None,
                trace_id=trace_id)
        if routed.intent == "greeting":
            return TurnResult(
                reply="Hello! I can help with claim status, billing, "
                      "coverage, appointments, your ID card, or "
                      "prescriptions. What would you like to do?",
                intent="greeting", confidence=routed.confidence,
                escalated=False, authenticated=session is not None,
                trace_id=trace_id)

        if routed.intent in PROTECTED_INTENTS and session is None:
            return TurnResult(
                reply="Before I can help with that, I need to verify your "
                      "identity — your member ID, date of birth, and the "
                      "last four digits of your phone number.",
                intent=routed.intent, confidence=routed.confidence,
                escalated=False, authenticated=False, trace_id=trace_id)

        if routed.intent == "coverage":
            answer = self.enterprise.coverage_answer(text)
            reply = answer or ("Coverage depends on your plan. Tell me the "
                               "service — for example physical therapy or "
                               "cardiology — and I will check it.")
            return TurnResult(reply=reply, intent="coverage",
                              confidence=routed.confidence, escalated=False,
                              authenticated=session is not None,
                              trace_id=trace_id)

        if routed.intent == "id_card":
            return TurnResult(
                reply="I have ordered a replacement ID card — it will arrive "
                      "in 7 to 10 business days. Your digital card is "
                      "available in your online account right now.",
                intent="id_card", confidence=routed.confidence,
                escalated=False, authenticated=True, trace_id=trace_id)

        if routed.intent == "pharmacy":
            return TurnResult(
                reply="Prescription refills go through your pharmacy. If you "
                      "tell me the medication name I can check whether it "
                      "needs a prior authorization.",
                intent="pharmacy", confidence=routed.confidence,
                escalated=False, authenticated=True, trace_id=trace_id)

        builder = FLOW_BUILDERS.get(routed.intent)
        if builder is None:  # pragma: no cover - guarded by routing table
            return TurnResult(
                reply="I can help with that — let me connect you with a "
                      "representative.",
                intent=routed.intent, confidence=routed.confidence,
                escalated=True, authenticated=session is not None,
                trace_id=trace_id)
        flow = builder()
        self._flows[session.token] = flow
        # The claims flow must collect a claim number first: if the opening
        # message did not include one, ask for it instead of feeding the
        # opening message to the collector step as if it were an answer.
        if (routed.intent == "claims_status"
                and "claim_number" not in routed.parameters):
            return TurnResult(reply=flow.current_step.prompt,
                              intent=routed.intent,
                              confidence=routed.confidence, escalated=False,
                              authenticated=True, trace_id=trace_id,
                              flow=routed.intent)
        reply, finished = flow.advance(
            routed.parameters.get("claim_number", text)
            if routed.intent == "claims_status" else text,
            self.enterprise, session.member_id)
        if finished:
            del self._flows[session.token]
        return TurnResult(reply=reply, intent=routed.intent,
                          confidence=routed.confidence, escalated=False,
                          authenticated=True, trace_id=trace_id,
                          flow=routed.intent)
