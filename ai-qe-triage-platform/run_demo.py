"""Demo: index the known-fix base, triage the latest seeded CI run.

Writes triage_report.json and triage_report.txt next to this file and
prints the gate verdict. Exit code matches the gate verdict (0 pass,
1 needs review, 2 block), so a pipeline step can run this directly.
"""

import sys

from qe_triage.cicd import gate_run, render_text, write_reports
from qe_triage.corpus import LATEST_RUN_ID, RUN_HISTORY, flatten_history
from qe_triage.rag import RagPipeline


def main():
    history = flatten_history()
    latest = RUN_HISTORY[LATEST_RUN_ID]
    report = gate_run(latest, history, pipeline=RagPipeline())
    write_reports(report, "triage_report.json", "triage_report.txt")
    print(render_text(report))
    print(f"Latest run: {LATEST_RUN_ID} ({len(latest)} tests)")
    return report["exit_code"]


if __name__ == "__main__":
    sys.exit(main())
