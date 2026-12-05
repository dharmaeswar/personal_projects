"""Run one question through the merchant-payments RAG pipeline.

Usage: python run_payments_demo.py "What is Harbor Lane Outfitters' authorization rate?"
Writes payments_report.txt next to this file.
"""

import sys

from bank_rag.payments import format_payments_report, run_payments_question

QUESTION = " ".join(sys.argv[1:]) or "Is Cascade Bistro Group within its chargeback and authorization limits?"

if __name__ == "__main__":
    result = run_payments_question(QUESTION)
    report = format_payments_report(result)
    print(report)
    with open("payments_report.txt", "w") as handle:
        handle.write(report + "\n")
