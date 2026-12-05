"""End-to-end subject access/export demo.

Seeds the same synthetic catalog as run_governance.py, classifies it,
then exports subject SUBJ-1007's records twice — once as the subject
themselves (full values) and once as an auditor (restricted fields
hashed, confidential fields partially masked) — and writes
``export_report.txt`` and ``export_report.json`` next to this file.

All data is synthetic and seeded in run_governance.py. Nothing here
touches a real Snowflake, S3, or Postgres system.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from governance.classify import classify_dataset  # noqa: E402
from governance.export import process_export  # noqa: E402
from run_governance import seed_catalog  # noqa: E402

EXPORT_SUBJECT = "SUBJ-1007"


def _classify(catalog) -> None:
    for dataset in catalog.all():
        result = classify_dataset(dataset.column_names(), dataset.rows)
        for col_name, classification in result.items():
            col = dataset.column(col_name)
            col.sensitivity = classification.sensitivity
            col.classification_rule = classification.rule


def run_demo() -> dict:
    catalog = seed_catalog()
    _classify(catalog)

    subject_export = process_export(catalog, EXPORT_SUBJECT, requester_role="subject")
    auditor_export = process_export(catalog, EXPORT_SUBJECT, requester_role="auditor")

    return {
        "subject_id": EXPORT_SUBJECT,
        "subject_export": subject_export.as_dict(),
        "auditor_export": auditor_export.as_dict(),
    }


def _render_text(report: dict) -> str:
    lines = [f"Subject access/export report — subject {report['subject_id']}", ""]
    for label, export in (("Subject (own records)", report["subject_export"]),
                          ("Auditor (masked view)", report["auditor_export"])):
        lines.append(f"{label} — request {export['request_id']}: "
                     f"{export['records_total']} records across "
                     f"{len(export['datasets_with_records'])} datasets")
        for entry in export["entries"]:
            held = " [LEGAL HOLD]" if entry["held"] else ""
            lines.append(f"  {entry['dataset']}: {entry['records_found']} record(s), "
                         f"{entry['masked_fields']} field(s) masked{held}")
        lines.append("")
    lines.append(f"Held datasets included and flagged: "
                 f"{', '.join(report['subject_export']['held_datasets']) or 'none'}")
    return "\n".join(lines) + "\n"


def main() -> None:
    report = run_demo()
    here = Path(__file__).resolve().parent
    (here / "export_report.txt").write_text(_render_text(report), encoding="utf-8")
    (here / "export_report.json").write_text(
        json.dumps(report, indent=2, default=str), encoding="utf-8")
    print(_render_text(report))


if __name__ == "__main__":
    main()
