"""Run the workforce scorecard and write the report + JSON."""

import json

from experience_science.data import generate
from experience_science.scorecard import build_scorecard, summarize, to_json


def main():
    rows = generate()
    scorecard = build_scorecard(rows)
    lines = [
        "Employee Experience Science — Workforce scorecard report",
        "Synthetic workforce of 1,200 employees (seed fixed). Annual",
        "targets are the scorecard's stated goals; RAG is Green on target,",
        "Amber within 10% of target, Red beyond that. See",
        "experience_science/scorecard.py for the targets and the rule.",
        "",
    ]
    lines.extend(summarize(scorecard))
    lines.append("")
    lines.append(
        "Caveat: quarters are seeded random slices of one cross-sectional "
        "snapshot, used to exercise the scorecard machinery — the Q4-vs-Q3 "
        "changes are sampling slices, not real trends. With real quarterly "
        "snapshots the same code compares actual quarters."
    )
    report = "\n".join(lines) + "\n"
    with open("scorecard_report.txt", "w") as f:
        f.write(report)
    with open("scorecard.json", "w") as f:
        f.write(to_json(scorecard) + "\n")
    print(report)


if __name__ == "__main__":
    main()
