"""Conversational assistant layer over the multi-agent RAG pipeline.

This is the shape of an Erica / Chat / Voice virtual-assistant front end:
a multi-turn session on a chat or voice channel, where the assistant
routes each turn (greeting, question, follow-up, escalation, or a request
it must refuse), resolves follow-ups against earlier turns, and still
runs every banking question through the same plan -> retrieve -> analyse
-> validate pipeline — so a spoken answer carries the same citations and
the same groundedness check as a chat answer.

Deterministic and offline: the pipeline agents are rule-based stand-ins,
so every turn is reproducible. A real LLM agent plugs into the same
interfaces.

Guardrails (deliberate, and tested):
- Account-specific requests ("my balance", "my loan", "transfer money")
  are refused: the assistant has no authenticated account context and
  never invents account figures. It offers the authenticated channel
  instead.
- A voice answer is a short spoken summary of the pipeline answer
  (first sentence, capped), because a voice channel cannot read out a
  long cited paragraph.
- Follow-ups ("what about BlueRock?", "and its leverage?") resolve the
  borrower from the previous turn instead of asking the user to repeat it.
- Escalation ("talk to a human") hands off with the transcript so far,
  instead of guessing.
"""

import re

from .corpus import BORROWERS
from .pipeline import run_question
from .retrieval import find_borrower

GREETING_RE = re.compile(r"^\s*(hi|hello|hey|good (morning|afternoon|evening))\b", re.I)
ESCALATION_RE = re.compile(
    r"\b(human|agent|representative|rep|talk to (a |someone|somebody)|"
    r"customer service|call (me|someone))\b", re.I)
ACCOUNT_RE = re.compile(
    r"\b(my|our) (account|balance|loan|card|payment|statement|transaction)"
    r"|\b(transfer|pay|send) (money|funds|\$|dollars)"
    r"|\bwhat('s| is) my\b", re.I)
FOLLOWUP_RE = re.compile(
    r"\b(what about|and (its|its|their|the)|how about|it'?s|its|their|that one)\b", re.I)

VOICE_SUMMARY_MAX_CHARS = 200


def _first_sentence(text):
    """First sentence of an answer, for the voice channel."""
    match = re.split(r"(?<=[.!?])\s+", text.strip(), maxsplit=1)
    return match[0] if match else text.strip()


class ChatSession:
    """One multi-turn conversation on one channel ('chat' or 'voice')."""

    def __init__(self, channel="chat", docs=None):
        if channel not in ("chat", "voice"):
            raise ValueError(f"unknown channel: {channel!r}")
        self.channel = channel
        self.docs = docs
        self.turns = []
        self.last_borrower = None

    def _resolve_followup(self, message):
        """Return the question to send to the pipeline.

        A turn that names no borrower but follows up on the previous turn
        inherits the previous turn's borrower, so "and its leverage?"
        after a BlueRock question is answered for BlueRock.
        """
        borrower = find_borrower(message)
        if borrower:
            return message, borrower
        if self.last_borrower and FOLLOWUP_RE.search(message):
            return f"{self.last_borrower}: {message}", self.last_borrower
        return message, None

    def _route(self, message):
        lowered = message.lower().strip()
        if GREETING_RE.match(lowered):
            return "greeting"
        if ESCALATION_RE.search(lowered):
            return "escalation"
        if ACCOUNT_RE.search(lowered):
            return "guardrail"
        return "question"

    def ask(self, message):
        """Handle one user turn; returns the turn record."""
        intent = self._route(message)

        if intent == "greeting":
            reply = ("Hello — I can answer questions about the borrowers in "
                     "our credit portfolio, using their published financials "
                     "and credit memos. What would you like to know?")
            turn = {"user": message, "intent": intent, "answer": reply,
                    "citations": [], "validation": "PASS",
                    "findings": [], "channel": self.channel}
        elif intent == "escalation":
            reply = ("I'll connect you with a representative. I have kept "
                     "this conversation so far, so they can pick up where "
                     "we left off.")
            turn = {"user": message, "intent": intent, "answer": reply,
                    "citations": [], "validation": "PASS",
                    "findings": [], "channel": self.channel,
                    "handoff_turns": len(self.turns)}
        elif intent == "guardrail":
            reply = ("I can't look up your account or move money here — "
                     "this assistant only answers questions about the "
                     "published borrower portfolio. Please sign in to your "
                     "account for balances, payments, and transfers.")
            turn = {"user": message, "intent": intent, "answer": reply,
                    "citations": [], "validation": "PASS",
                    "findings": [], "channel": self.channel}
        else:
            question, borrower = self._resolve_followup(message)
            result = run_question(question, docs=self.docs)
            if borrower:
                self.last_borrower = borrower
            elif result["plan"].get("borrower"):
                self.last_borrower = result["plan"]["borrower"]
            answer = result["answer"]
            if self.channel == "voice":
                answer = _first_sentence(answer)
                if len(answer) > VOICE_SUMMARY_MAX_CHARS:
                    answer = answer[:VOICE_SUMMARY_MAX_CHARS].rsplit(" ", 1)[0] + "."
            turn = {"user": message, "intent": intent, "answer": answer,
                    "citations": result["citations"],
                    "validation": result["validation"]["verdict"],
                    "findings": result["validation"]["findings"],
                    "channel": self.channel,
                    "resolved_question": question}

        self.turns.append(turn)
        return turn

    def summary(self):
        """Session stats: turns, groundedness, escalations, refusals."""
        questions = [t for t in self.turns if t["intent"] == "question"]
        grounded = sum(1 for t in questions if t["validation"] == "PASS")
        return {
            "channel": self.channel,
            "turns": len(self.turns),
            "questions": len(questions),
            "grounded": grounded,
            "groundedness": (grounded / len(questions)) if questions else 1.0,
            "escalations": sum(1 for t in self.turns if t["intent"] == "escalation"),
            "guardrail_refusals": sum(1 for t in self.turns if t["intent"] == "guardrail"),
            "cited_turns": sum(1 for t in questions if t["citations"]),
        }


def format_transcript(session):
    """Plain-text transcript of the session, with validation per turn."""
    lines = [f"Assistant session — channel: {session.channel}", ""]
    for i, turn in enumerate(session.turns, 1):
        lines.append(f"Turn {i} [{turn['intent']}] User: {turn['user']}")
        lines.append(f"  Assistant: {turn['answer']}")
        if turn["citations"]:
            lines.append(f"  Citations: {', '.join(turn['citations'])}")
        lines.append(f"  Validation: {turn['validation']}")
        for finding in turn["findings"]:
            lines.append(f"    Finding: {finding}")
    stats = session.summary()
    lines += ["",
              f"Turns: {stats['turns']}, questions: {stats['questions']}, "
              f"grounded: {stats['grounded']}/{stats['questions']}, "
              f"escalations: {stats['escalations']}, "
              f"guardrail refusals: {stats['guardrail_refusals']}"]
    return "\n".join(lines)
