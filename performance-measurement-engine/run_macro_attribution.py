"""Demo: macro-strategy attribution with an RFP-ready summary.

Runs the seeded synthetic macro book through the attribution engine,
prints the client-ready summary, and writes the RFP artefacts a
product specialist would attach to a response: a plain-language
summary text and a CSV of the market / signal / theme tables that
opens in Excel.
"""

import os

from perf.macro_attribution import (
    demo_book,
    macro_attribution,
    rfp_summary_text,
    write_rfp_csv,
)

OUT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "demo_out")


def main():
    result = macro_attribution(demo_book())
    text = rfp_summary_text(result, "Macro Strategies", "Q3 2026")
    print(text)
    os.makedirs(OUT_DIR, exist_ok=True)
    summary_path = os.path.join(OUT_DIR, "macro_attribution_rfp_summary.txt")
    with open(summary_path, "w") as handle:
        handle.write(text + "\n")
    csv_path = os.path.join(OUT_DIR, "macro_attribution_rfp.csv")
    write_rfp_csv(result, csv_path)
    print("\nWrote %s and %s" % (summary_path, csv_path))


if __name__ == "__main__":
    main()
