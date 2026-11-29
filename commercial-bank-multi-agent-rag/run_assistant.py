"""Run a scripted multi-turn conversation through the assistant.

Usage: python run_assistant.py [chat|voice]
Writes assistant_report.txt next to this file.
"""

import sys

from bank_rag.assistant import ChatSession, format_transcript

CONVERSATION = [
    "Hello",
    "What is BlueRock Packaging Co's leverage ratio?",
    "And its interest coverage?",
    "Is it in compliance with its covenants?",
    "What is my account balance?",
    "Let me talk to a human please",
]

CHANNEL = sys.argv[1] if len(sys.argv) > 1 else "chat"

if __name__ == "__main__":
    session = ChatSession(channel=CHANNEL)
    for message in CONVERSATION:
        session.ask(message)
    report = format_transcript(session)
    print(report)
    with open("assistant_report.txt", "w") as handle:
        handle.write(report + "\n")
