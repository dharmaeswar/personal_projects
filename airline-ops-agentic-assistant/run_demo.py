"""Demo: recover the cancelled DL1042 passengers end to end."""

from airlineops.agent import RecoveryAgent
from airlineops.classifier import MessageClassifier, evaluate
from airlineops.data import (LABELLED_MESSAGES, build_disruptions,
                             build_passengers, build_schedule)


def main() -> None:
    classifier = MessageClassifier().fit(LABELLED_MESSAGES)
    # Hold out the last 6 labelled messages for a quick evaluation.
    train, held = LABELLED_MESSAGES[:-6], LABELLED_MESSAGES[-6:]
    eval_classifier = MessageClassifier().fit(train)
    print("Classifier evaluation on 6 held-out messages:")
    print(evaluate(eval_classifier, held))

    agent = RecoveryAgent(build_schedule(), classifier)
    disruptions = {d.flight: d for d in build_disruptions()}
    for passenger in build_passengers():
        disruption = disruptions.get(passenger.flight)
        if disruption is None:
            print(f"{passenger.ref}: no disruption on {passenger.flight}")
            continue
        plan = agent.recover(passenger, disruption.kind)
        print(f"\n{passenger.ref} ({passenger.name}) on {passenger.flight} "
              f"[{disruption.kind}]")
        print(f"  classification: {plan.classification}")
        print(f"  policy hits: {plan.policy_hits}")
        print(f"  action: {plan.action} -> {plan.new_flight}")
        print(f"  message blocked: {plan.message_blocked}")
        print(f"  message: {plan.message_to_passenger}")
        print(f"  steps used: {plan.trace['steps_used']}, "
              f"tokens: {plan.trace['total_tokens']}")


if __name__ == "__main__":
    main()
