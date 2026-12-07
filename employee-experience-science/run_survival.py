"""Run the survival (time-to-attrition) analysis and write the report."""

from experience_science.data import generate
from experience_science.survival import survival_by_segment, summarize


def main():
    rows = generate()
    results = survival_by_segment(rows)
    lines = [
        "Employee Experience Science — Survival (time-to-attrition) report",
        "Synthetic workforce of 1,200 employees (seed fixed). Time under",
        "observation is tenure_years; attrition is the event; employees",
        "still employed are right-censored at their tenure. See",
        "experience_science/survival.py for the stated assumption.",
        "",
    ]
    lines.extend(summarize(results))
    lines.append("")
    lines.append(
        "Read it as retention, not headcount: a group can have the same "
        "overall attrition rate as another and still lose people sooner, "
        "which is what the log-rank test checks."
    )
    lines.append(
        "Caveat: medians sit in the thin tail of the curve — few employees "
        "are observed past 11 years of tenure, so one late departure moves "
        "the curve a lot there. Treat medians as indicative, not precise; "
        "the 1-year retention figures and the log-rank tests are the "
        "reliable read."
    )
    report = "\n".join(lines) + "\n"
    with open("survival_report.txt", "w") as f:
        f.write(report)
    print(report)


if __name__ == "__main__":
    main()
