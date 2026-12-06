"""Chatbots and Copilot agents (Copilot Studio shape).

A Copilot agent routes a user's message to an intent by keyword rules,
answers from a small knowledge base, and escalates to a human when the
message matches no intent or the user asks for one. Every turn is logged
for the admin flow that reviews agent performance.

This is a deterministic rule-based model in standard-library Python. No
live language model is called and no real Copilot Studio agent is built;
a live model plugs into the same intent/answer interface.
"""

from __future__ import annotations

# Intent -> keywords that trigger it, and the canned answer the agent gives.
INTENTS = {
    "reset_password": {
        "keywords": ["password", "reset", "locked out", "cannot log in"],
        "answer": (
            "To reset your password, open the IT self-service portal, choose "
            "'Reset password', and follow the emailed link. If the link has "
            "expired, ask for a new one from the same page."
        ),
    },
    "flow_failed": {
        "keywords": ["flow failed", "automation failed", "run failed", "error in flow"],
        "answer": (
            "Open the admin flow run history, find the failed run, and check "
            "the step that stopped. Common causes are a changed screen layout "
            "or an expired login — re-run after fixing that step."
        ),
    },
    "request_access": {
        "keywords": ["access", "permission", "grant me", "add me to"],
        "answer": (
            "Access requests need your manager's approval. Send the environment "
            "name and the role you need to the platform admin team; approval "
            "usually takes one business day."
        ),
    },
    "invoice_status": {
        "keywords": ["invoice", "payment status", "paid yet"],
        "answer": (
            "Invoice status lives in the billing portal. Give me the account "
            "ID and I can look up the latest invoice total and status."
        ),
    },
}

ESCALATION_WORDS = ["human", "agent", "person", "escalate", "speak to someone"]


class CopilotAgent:
    """A rule-based Copilot agent with escalation and a session log."""

    def __init__(self, name="ops-copilot"):
        self.name = name
        self.sessions = []  # every turn: user message, intent, answer, escalated

    def _match_intent(self, message):
        text = message.lower()
        for intent, spec in INTENTS.items():
            if any(kw in text for kw in spec["keywords"]):
                return intent
        return None

    def reply(self, message):
        text = message.lower()
        escalate = any(w in text for w in ESCALATION_WORDS)
        intent = None if escalate else self._match_intent(message)
        if escalate:
            answer = (
                "Connecting you to a human agent. Your conversation so far is "
                "attached so you do not have to repeat it."
            )
        elif intent is None:
            answer = (
                "I could not match that to a known request, so I am escalating "
                "it to a human agent with your message attached."
            )
            escalate = True
        else:
            answer = INTENTS[intent]["answer"]
        turn = {
            "message": message,
            "intent": intent,
            "answer": answer,
            "escalated": escalate,
        }
        self.sessions.append(turn)
        return turn

    def escalation_rate(self):
        if not self.sessions:
            return 0.0
        escalated = sum(1 for t in self.sessions if t["escalated"])
        return round(escalated / len(self.sessions) * 100, 1)
