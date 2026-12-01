"""Synthetic airline operations data: flights, passengers, disruptions.

All data is synthetic and seeded. No real airline, flight, passenger, or
booking data is used.
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Flight:
    number: str
    origin: str
    destination: str
    departs: str  # HH:MM local
    arrives: str
    seats_free: int
    status: str = "ON TIME"


@dataclass(frozen=True)
class Passenger:
    ref: str
    name: str
    flight: str
    message: str


@dataclass(frozen=True)
class Disruption:
    flight: str
    kind: str  # CANCELLED | DELAYED
    reason: str


def build_schedule(seed: int = 7) -> list[Flight]:
    """A small synthetic evening bank out of ATL, all on 2026-12-01."""
    rng = random.Random(seed)
    rows = [
        ("DL1042", "ATL", "JFK", "17:05", "19:42", 0, "CANCELLED"),
        ("DL1188", "ATL", "JFK", "19:20", "21:58", 14, "ON TIME"),
        ("DL1240", "ATL", "JFK", "21:05", "23:40", 22, "ON TIME"),
        ("DL0917", "ATL", "LGA", "18:10", "20:35", 3, "DELAYED"),
        ("DL0550", "ATL", "BOS", "18:45", "21:12", 9, "ON TIME"),
        ("DL2201", "ATL", "ORD", "17:50", "19:15", 0, "ON TIME"),
        ("DL2330", "ATL", "ORD", "20:05", "21:30", 17, "ON TIME"),
        ("DL0774", "ATL", "MIA", "19:00", "21:05", 6, "ON TIME"),
    ]
    flights = []
    for number, org, dst, dep, arr, seats, status in rows:
        if seats == 0 and status == "ON TIME":
            seats = rng.randint(1, 8)
        flights.append(Flight(number, org, dst, dep, arr, seats, status))
    return flights


def build_passengers() -> list[Passenger]:
    return [
        Passenger("PAX-1001", "A. Rivera", "DL1042",
                  "My flight was cancelled and I need to get to New York tonight, please help me rebook."),
        Passenger("PAX-1002", "J. Chen", "DL1042",
                  "This is so frustrating, I have a meeting tomorrow morning and now I am stuck."),
        Passenger("PAX-1003", "S. Patel", "DL0917",
                  "How long is the delay? I just want information about my flight status."),
        Passenger("PAX-1004", "M. Okafor", "DL1042",
                  "I would like a refund for my cancelled flight please."),
    ]


def build_disruptions() -> list[Disruption]:
    return [
        Disruption("DL1042", "CANCELLED", "aircraft maintenance"),
        Disruption("DL0917", "DELAYED", "weather at destination"),
    ]


# Operations knowledge base: the policy text retrieval grounds on.
KNOWLEDGE_DOCS = [
    ("POL-001", "Rebooking policy: a passenger on a cancelled flight may be "
                "rebooked on the next available flight to the same destination "
                "at no charge, including a nearby airport in the same metro area."),
    ("POL-002", "Rebooking policy: never rebook a passenger onto a flight with "
                "zero free seats; always check seat availability before confirming."),
    ("POL-003", "Delay compensation: for delays over three hours the passenger "
                "is offered a meal voucher and may request a refund instead of travel."),
    ("POL-004", "Airport handling: LaGuardia and JFK are both New York airports; "
                "a rebooking to either airport satisfies a New York destination."),
    ("POL-005", "Notification rule: the passenger message must name only that "
                "passenger's own new flight and booking reference, never another "
                "passenger's details."),
    ("POL-006", "Escalation rule: if no alternate flight exists the same evening, "
                "offer a hotel voucher and rebook on the first flight next morning."),
]

# Labelled passenger messages for the classifier: (message, sentiment, intent).
LABELLED_MESSAGES = [
    ("My flight was cancelled and I need to get to New York tonight", "frustrated", "rebook"),
    ("Please rebook me on the next flight to Boston", "neutral", "rebook"),
    ("I need another flight today, can you move me?", "neutral", "rebook"),
    ("This is so frustrating, I am stuck at the airport", "frustrated", "complaint"),
    ("I am very unhappy with this delay and the lack of information", "frustrated", "complaint"),
    ("Terrible experience, nobody is telling us anything", "frustrated", "complaint"),
    ("How long is the delay?", "neutral", "information"),
    ("What is the status of my flight?", "neutral", "information"),
    ("Can you tell me when we will board?", "neutral", "information"),
    ("I would like a refund for my cancelled flight please", "neutral", "refund"),
    ("Please refund my ticket, I no longer want to travel", "neutral", "refund"),
    ("I want my money back for this cancelled trip", "frustrated", "refund"),
    ("Thank you, the rebooking worked and I am all set", "satisfied", "information"),
    ("Great help, I am on the new flight now", "satisfied", "information"),
    ("Thanks for sorting this out quickly", "satisfied", "information"),
    ("I am happy with the new flight time", "satisfied", "rebook"),
    ("The agent was wonderful and fixed everything", "satisfied", "complaint"),
    ("Please help me change to an earlier flight", "neutral", "rebook"),
    ("Can I switch to the evening flight instead?", "neutral", "rebook"),
    ("Why was my flight cancelled with no explanation?", "frustrated", "complaint"),
    ("This delay is unacceptable and I missed my connection", "frustrated", "complaint"),
    ("I need a hotel for tonight since there is no flight", "neutral", "rebook"),
    ("Is there a meal voucher for this long delay?", "neutral", "information"),
    ("I want to cancel and get a full refund", "neutral", "refund"),
    ("Your team handled this really well, thank you", "satisfied", "information"),
    ("I am pleased the new flight leaves soon", "satisfied", "rebook"),
    ("The wait has been awful and I am angry", "frustrated", "complaint"),
    ("Could you check if seats are open on the later flight?", "neutral", "rebook"),
    ("What are my options after this cancellation?", "neutral", "information"),
    ("Please give me my money back now", "frustrated", "refund"),
]
