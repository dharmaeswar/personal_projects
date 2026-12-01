"""Recovery agent: the orchestrator.

Given a disruption event, the agent retrieves the governing policy,
classifies the passenger's message, plans tool calls, executes them
inside the runtime, guardrails the outgoing message, and returns a
recovery plan with a full observability trace.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .agentcore import AgentRuntime
from .classifier import MessageClassifier
from .data import KNOWLEDGE_DOCS, Flight, Passenger
from .guardrails import Guardrails
from .retrieval import build_knowledge_store
from .tools import ToolRegistry


@dataclass
class RecoveryPlan:
    passenger_ref: str
    original_flight: str
    new_flight: str | None
    action: str  # REBOOKED | HOTEL_AND_NEXT_MORNING | INFORMATION_ONLY
    message_to_passenger: str
    message_blocked: bool
    policy_hits: list[str] = field(default_factory=list)
    classification: dict[str, str] = field(default_factory=dict)
    trace: dict = field(default_factory=dict)


# Metro-area equivalence: JFK and LGA both serve New York.
METRO = {"JFK": {"JFK", "LGA"}, "LGA": {"JFK", "LGA"}}


class RecoveryAgent:
    """Disruption-recovery agent built on the runtime, tools, and guardrails."""

    SCOPES = {"ops.read", "booking.write", "notify.send"}

    def __init__(self, flights: list[Flight], classifier: MessageClassifier):
        self.flights = {f.number: f for f in flights}
        self.classifier = classifier
        self.store = build_knowledge_store(KNOWLEDGE_DOCS)
        self.registry = ToolRegistry()
        self.runtime = AgentRuntime("recovery-agent", step_budget=12)
        self.bookings: dict[str, str] = {}  # passenger ref -> new flight
        self._register_tools()

    # -- tools ---------------------------------------------------------
    def _register_tools(self) -> None:
        self.registry.register(
            "find_alternates", {"ops.read"}, self._find_alternates,
            "Find alternate flights to the same destination with free seats.")
        self.registry.register(
            "rebook", {"booking.write"}, self._rebook,
            "Rebook a passenger onto a flight with free seats.")
        self.registry.register(
            "notify_passenger", {"notify.send"}, lambda **kw: "queued",
            "Queue a notification message for a passenger.")

    def _find_alternates(self, destination: str, after: str) -> list[Flight]:
        dests = METRO.get(destination, {destination})
        alts = [f for f in self.flights.values()
                if f.destination in dests and f.status == "ON TIME"
                and f.seats_free > 0 and f.departs >= after]
        return sorted(alts, key=lambda f: f.departs)

    def _rebook(self, passenger_ref: str, flight_number: str) -> str:
        flight = self.flights[flight_number]
        if flight.seats_free <= 0:
            raise ValueError(f"flight {flight_number} has no free seats")
        self.bookings[passenger_ref] = flight_number
        return f"{passenger_ref} rebooked on {flight_number}"

    # -- orchestration -------------------------------------------------
    def recover(self, passenger: Passenger, disruption_kind: str) -> RecoveryPlan:
        session = self.runtime.new_session()
        original = self.flights[passenger.flight]

        # 1. Retrieve governing policy.
        query = f"{disruption_kind} flight rebooking {original.destination}"
        hits = self.runtime.run_step(
            session, "retrieve-policy", "retrieve",
            lambda: self.store.search(query, top_k=3), tokens=120)
        policy_ids = [h.doc_id for h in hits]

        # 2. Classify the passenger's message (sentiment + intent).
        classification = self.runtime.run_step(
            session, "classify-message", "classify",
            lambda: self.classifier.classify(passenger.message), tokens=60)

        # 3. Find alternates and rebook, or fall back to hotel + morning.
        if classification["intent"] == "refund":
            plan = self._refund_plan(passenger, original, policy_ids, classification)
            plan.trace = session.to_dict()
            return plan

        alts = self.runtime.run_step(
            session, "find-alternates", "tool",
            lambda: self.registry.call(
                "find_alternates", "recovery-agent", self.SCOPES,
                destination=original.destination, after=original.departs))
        if alts:
            new_flight = alts[0]
            self.runtime.run_step(
                session, "rebook", "tool",
                lambda: self.registry.call(
                    "rebook", "recovery-agent", self.SCOPES,
                    passenger_ref=passenger.ref,
                    flight_number=new_flight.number))
            action = "REBOOKED"
            message = (f"Hi {passenger.name}, your flight {original.number} was "
                       f"{disruption_kind.lower()}. You have been rebooked on "
                       f"{new_flight.number} departing {new_flight.origin} at "
                       f"{new_flight.departs}, arriving {new_flight.destination} "
                       f"at {new_flight.arrives}. We are sorry for the disruption.")
        else:
            new_flight = None
            action = "HOTEL_AND_NEXT_MORNING"
            message = (f"Hi {passenger.name}, your flight {original.number} was "
                       f"{disruption_kind.lower()} and no alternate flight is "
                       f"available this evening. We have arranged a hotel voucher "
                       f"and will rebook you on the first flight tomorrow morning.")

        # 4. Guardrail the outbound message before it is sent.
        guardrails = Guardrails(set(self.flights), passenger.name)
        checked = self.runtime.run_step(
            session, "guardrail-check", "guardrail",
            lambda: guardrails.check(message), tokens=40)
        self.runtime.run_step(
            session, "notify-passenger", "tool",
            lambda: self.registry.call(
                "notify_passenger", "recovery-agent", self.SCOPES,
                passenger_ref=passenger.ref, message=checked.safe_text))

        return RecoveryPlan(
            passenger_ref=passenger.ref,
            original_flight=original.number,
            new_flight=new_flight.number if new_flight else None,
            action=action,
            message_to_passenger=checked.safe_text,
            message_blocked=not checked.allowed,
            policy_hits=policy_ids,
            classification=classification,
            trace=session.to_dict(),
        )

    def _refund_plan(self, passenger: Passenger, original: Flight,
                     policy_ids: list[str],
                     classification: dict[str, str]) -> RecoveryPlan:
        message = (f"Hi {passenger.name}, we are sorry your flight "
                   f"{original.number} was disrupted. Your refund request has "
                   f"been recorded and our team will process it within 7 days.")
        return RecoveryPlan(
            passenger_ref=passenger.ref,
            original_flight=original.number,
            new_flight=None,
            action="INFORMATION_ONLY",
            message_to_passenger=message,
            message_blocked=False,
            policy_hits=policy_ids,
            classification=classification,
        )
