"""Demo: recover the cancelled DL1042 passengers end to end, then run the
contact-center copilot on the same passengers."""

from airlineops.agent import RecoveryAgent
from airlineops.classifier import MessageClassifier, evaluate
from airlineops.contact_center import ContactCenterCopilot, ContactMessage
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

    # Contact-center copilot: route, draft, evaluate, and summarise.
    print("\nContact-center copilot (voice + chat):")
    copilot = ContactCenterCopilot(build_schedule(), classifier)
    passengers = {p.ref: p for p in build_passengers()}
    for passenger in build_passengers():
        message = ContactMessage("chat", passenger.message,
                                 passenger.ref, passenger.name)
        routing = copilot.route(message)
        draft = copilot.draft_assist(message, passenger)
        evaluation = copilot.evaluate_draft(draft, passenger)
        print(f"\n{passenger.ref} ({passenger.name}) [{message.channel}]")
        print(f"  route: {routing.queue} (intent {routing.intent}, "
              f"confidence {routing.confidence}, handoff "
              f"{routing.handoff_to_human})")
        print(f"  draft: {draft.text}")
        print(f"  evaluation: {evaluation.verdict} "
              f"(grounded {evaluation.grounded}, policy cited "
              f"{evaluation.policy_cited}, guardrail "
              f"{evaluation.guardrail_pass}, ~{evaluation.estimated_tokens} tokens)")
    # One frustrated complaint on voice: escalate with a summary.
    passenger = passengers["PAX-1002"]
    conversation = [
        ("passenger", passenger.message),
        ("agent", "I am sorry. Let me check your options."),
    ]
    message = ContactMessage("voice", passenger.message,
                             passenger.ref, passenger.name)
    summary = copilot.summarize(conversation, message, passenger,
                                action="escalated to human agent",
                                outcome="passenger awaiting callback")
    print(f"\nVoice escalation summary for {passenger.ref}: "
          f"{summary.turns} turns, intent {summary.intent}, "
          f"handoff {summary.handoff_to_human}, action: {summary.action}")


if __name__ == "__main__":
    main()
