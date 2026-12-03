"""Contact-center copilot: conversational AI for airline voice/chat support.

This is the contact-center half of the posting: the agent-assist layer a
human contact-center agent works with on voice and chat. It routes each
incoming passenger message to the right queue, drafts a grounded reply
for the agent from retrieved policy, summarises the conversation for
handoff, and scores every draft for groundedness, policy citation, and
guardrail compliance before it is shown to an agent.

No live LLM is called: the draft is assembled deterministically from
retrieved policy and schedule data, and the structured prompt that a
real LLM call would receive is built alongside it (``build_prompt``) so
the prompt-engineering surface is explicit and testable offline. The
classifier, retrieval, and guardrails are the same modules the recovery
agent uses, so the copilot and the recovery agent cannot drift apart.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from .classifier import MessageClassifier
from .data import KNOWLEDGE_DOCS, Flight, Passenger
from .guardrails import Guardrails
from .retrieval import build_knowledge_store

_FLIGHT_RE = re.compile(r"\b[A-Z]{2}\d{3,4}\b")
_POLICY_RE = re.compile(r"\b(?:POL|CH)-\d{3}\b")

# Contact-center channel rules, kept in the same knowledge store as the
# operations policy so retrieval grounds on both.
CONTACT_DOCS = [
    ("CH-001", "Contact center: verify the passenger's identity (booking "
               "reference plus last name) before sharing booking details "
               "on voice or chat."),
    ("CH-002", "Contact center voice channel: read flight numbers back "
               "digit by digit and confirm the destination before rebooking."),
    ("CH-003", "Contact center chat channel: keep replies short, one action "
               "per message, and confirm each step before moving on."),
    ("CH-004", "Contact center escalation: a frustrated passenger with a "
               "complaint, or any request the assistant cannot ground in "
               "policy, goes to a human agent with the full conversation "
               "summary."),
    ("CH-005", "Contact center: never share another passenger's name or "
               "booking reference; the agent sees only the caller's own "
               "booking."),
]

QUEUE_FOR_INTENT = {
    "rebook": "REBOOKING",
    "refund": "REFUNDS",
    "information": "STATUS_INFO",
    "complaint": "COMPLAINTS",
}

# Below this routing confidence the message goes to a human, not a queue.
ROUTING_CONFIDENCE_FLOOR = 0.40

CHANNELS = ("voice", "chat")


@dataclass
class ContactMessage:
    channel: str  # voice | chat
    text: str
    passenger_ref: str = ""
    passenger_name: str = ""


@dataclass
class RoutingDecision:
    queue: str
    intent: str
    sentiment: str
    confidence: float
    handoff_to_human: bool
    reason: str


@dataclass
class AssistDraft:
    text: str
    prompt: str
    policy_hits: list[str] = field(default_factory=list)
    guardrail_blocked: bool = False
    violations: list[str] = field(default_factory=list)


@dataclass
class ConversationSummary:
    passenger_ref: str
    channel: str
    turns: int
    intent: str
    sentiment: str
    issue: str
    action: str
    outcome: str
    handoff_to_human: bool


@dataclass
class DraftEvaluation:
    grounded: bool
    policy_cited: bool
    guardrail_pass: bool
    overall: float
    verdict: str  # PASS | FAIL
    estimated_tokens: int


class ContactCenterCopilot:
    """Agent-assist copilot for airline contact-center voice and chat."""

    def __init__(self, flights: list[Flight], classifier: MessageClassifier):
        self.flights = {f.number: f for f in flights}
        self.classifier = classifier
        self.store = build_knowledge_store(KNOWLEDGE_DOCS + CONTACT_DOCS)

    # -- routing -------------------------------------------------------
    def route(self, message: ContactMessage) -> RoutingDecision:
        if message.channel not in CHANNELS:
            raise ValueError(f"unknown channel: {message.channel}")
        classification = self.classifier.classify(message.text)
        intent = classification["intent"]
        sentiment = classification["sentiment"]
        proba = self.classifier.intent.predict_proba(message.text)
        confidence = max(proba.values())
        if confidence < ROUTING_CONFIDENCE_FLOOR:
            return RoutingDecision(
                queue="GENERAL", intent=intent, sentiment=sentiment,
                confidence=confidence, handoff_to_human=True,
                reason="routing confidence below floor; needs a human")
        queue = QUEUE_FOR_INTENT[intent]
        handoff = sentiment == "frustrated" and intent == "complaint"
        reason = ("frustrated complaint; escalate to a human agent with summary"
                  if handoff else f"routed to {queue}")
        return RoutingDecision(queue, intent, sentiment, confidence,
                               handoff, reason)

    # -- grounded agent-assist draft -----------------------------------
    def build_prompt(self, message: ContactMessage,
                     policy_hits: list[str]) -> str:
        """The structured prompt a real LLM call would receive.

        Built, not sent: retrieval output, passenger context, channel
        rules, and the guardrail constraints are all in the prompt, so
        prompt engineering is testable without a model call.
        """
        policy_text = "\n".join(
            f"- [{doc_id}] {text}"
            for doc_id, text in (KNOWLEDGE_DOCS + CONTACT_DOCS)
            if doc_id in policy_hits)
        return (
            "You are an airline contact-center assistant.\n"
            f"Channel: {message.channel}. Passenger: {message.passenger_name} "
            f"({message.passenger_ref}).\n"
            "Answer only from the policy below and the flight schedule. "
            "Cite the policy IDs you use. Never invent a flight number and "
            "never share another passenger's details.\n"
            f"Policy:\n{policy_text}\n"
            f"Passenger message: {message.text}\n"
            "Draft a short reply for the human agent to send."
        )

    def draft_assist(self, message: ContactMessage,
                     passenger: Passenger) -> AssistDraft:
        classification = self.classifier.classify(message.text)
        intent = classification["intent"]
        hits = self.store.search(message.text, top_k=3)
        policy_ids = [h.doc_id for h in hits]
        prompt = self.build_prompt(message, policy_ids)
        original = self.flights.get(passenger.flight)
        text = self._draft_text(message, passenger, original, intent, policy_ids)
        guardrails = Guardrails(set(self.flights), passenger.name)
        checked = guardrails.check(text)
        return AssistDraft(
            text=checked.safe_text,
            prompt=prompt,
            policy_hits=policy_ids,
            guardrail_blocked=not checked.allowed,
            violations=checked.violations,
        )

    def _draft_text(self, message: ContactMessage, passenger: Passenger,
                    original: Flight | None, intent: str,
                    policy_ids: list[str]) -> str:
        cite = " ".join(f"[{doc_id}]" for doc_id in policy_ids)
        name = passenger.name
        if intent == "rebook" and original is not None:
            alt = self._next_alternate(original)
            if alt is not None:
                return (f"Hi {name}, your flight {original.number} to "
                        f"{original.destination} is {original.status.lower()}. "
                        f"The next flight with free seats is {alt.number}, "
                        f"departing {alt.departs} and arriving "
                        f"{alt.arrives}. I can rebook you at no charge. "
                        f"{cite}")
            return (f"Hi {name}, your flight {original.number} to "
                    f"{original.destination} is {original.status.lower()} "
                    f"and no alternate flight is available this evening. "
                    f"We can arrange a hotel voucher and rebook you on the "
                    f"first flight tomorrow morning. {cite}")
        if intent == "refund":
            return (f"Hi {name}, your refund request for flight "
                    f"{passenger.flight} has been recorded and will be "
                    f"processed within 7 days. {cite}")
        if intent == "information" and original is not None:
            return (f"Hi {name}, your flight {original.number} to "
                    f"{original.destination} is {original.status.lower()}, "
                    f"departing {original.departs} and arriving "
                    f"{original.arrives}. {cite}")
        return (f"Hi {name}, I am sorry for the trouble with flight "
                f"{passenger.flight}. I will pass this to a human agent "
                f"with a summary of our conversation. {cite}")

    def _next_alternate(self, original: Flight) -> Flight | None:
        dests = {"JFK": {"JFK", "LGA"}, "LGA": {"JFK", "LGA"}}.get(
            original.destination, {original.destination})
        alts = [f for f in self.flights.values()
                if f.destination in dests and f.status == "ON TIME"
                and f.seats_free > 0 and f.departs >= original.departs]
        return sorted(alts, key=lambda f: f.departs)[0] if alts else None

    # -- conversation summary ------------------------------------------
    def summarize(self, conversation: list[tuple[str, str]],
                  message: ContactMessage, passenger: Passenger,
                  action: str, outcome: str) -> ConversationSummary:
        classification = self.classifier.classify(message.text)
        routing = self.route(message)
        issue = next((text for speaker, text in conversation
                      if speaker == "passenger"), message.text)
        return ConversationSummary(
            passenger_ref=passenger.ref,
            channel=message.channel,
            turns=len(conversation),
            intent=classification["intent"],
            sentiment=classification["sentiment"],
            issue=issue,
            action=action,
            outcome=outcome,
            handoff_to_human=routing.handoff_to_human,
        )

    # -- evaluation harness ---------------------------------------------
    def evaluate_draft(self, draft: AssistDraft,
                       passenger: Passenger) -> DraftEvaluation:
        grounded = all(f in self.flights
                       for f in _FLIGHT_RE.findall(draft.text))
        policy_cited = bool(_POLICY_RE.search(draft.text))
        guardrails = Guardrails(set(self.flights), passenger.name)
        guardrail_pass = guardrails.check(draft.text).allowed
        score = (grounded + policy_cited + guardrail_pass) / 3
        return DraftEvaluation(
            grounded=grounded,
            policy_cited=policy_cited,
            guardrail_pass=guardrail_pass,
            overall=round(score, 3),
            verdict="PASS" if score == 1.0 else "FAIL",
            estimated_tokens=int(len(draft.text.split()) * 1.3),
        )
