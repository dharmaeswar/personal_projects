"""CLI for the Airline Ops Agentic Assistant.

Usage:
    python -m airlineops.cli recover --flight DL1042 --passenger PAX-1001
    python -m airlineops.cli classify --message "My flight was cancelled"
    python -m airlineops.cli briefing
"""

from __future__ import annotations

import argparse
import json

from .agent import RecoveryAgent
from .classifier import MessageClassifier
from .data import (LABELLED_MESSAGES, build_disruptions, build_passengers,
                   build_schedule)


def _build_agent() -> RecoveryAgent:
    classifier = MessageClassifier().fit(LABELLED_MESSAGES)
    return RecoveryAgent(build_schedule(), classifier)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="airlineops")
    sub = parser.add_subparsers(dest="command", required=True)

    rec = sub.add_parser("recover", help="Recover a disrupted passenger")
    rec.add_argument("--flight", required=True)
    rec.add_argument("--passenger", required=True)

    cls = sub.add_parser("classify", help="Classify a passenger message")
    cls.add_argument("--message", required=True)

    sub.add_parser("briefing", help="Show disruptions and the schedule")

    args = parser.parse_args(argv)
    if args.command == "recover":
        agent = _build_agent()
        passengers = {p.ref: p for p in build_passengers()}
        disruptions = {d.flight: d for d in build_disruptions()}
        passenger = passengers[args.passenger]
        disruption = disruptions[args.flight]
        plan = agent.recover(passenger, disruption.kind)
        print(json.dumps({
            "passenger": plan.passenger_ref,
            "original_flight": plan.original_flight,
            "new_flight": plan.new_flight,
            "action": plan.action,
            "classification": plan.classification,
            "policy_hits": plan.policy_hits,
            "message_blocked": plan.message_blocked,
            "message": plan.message_to_passenger,
            "steps_used": plan.trace["steps_used"],
            "total_tokens": plan.trace["total_tokens"],
        }, indent=2))
        return 0
    if args.command == "classify":
        classifier = MessageClassifier().fit(LABELLED_MESSAGES)
        print(json.dumps(classifier.classify(args.message), indent=2))
        return 0
    if args.command == "briefing":
        for d in build_disruptions():
            print(f"{d.flight}: {d.kind} — {d.reason}")
        for f in build_schedule():
            print(f"{f.number} {f.origin}->{f.destination} dep {f.departs} "
                  f"seats_free={f.seats_free} {f.status}")
        return 0
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
