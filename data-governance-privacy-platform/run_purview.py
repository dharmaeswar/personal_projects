"""Demo: Purview-style discovery, auto-labeling and DLP policy checks.

Synthetic documents only. Writes purview_report.txt + purview_report.json.
"""
import json

from governance.purview import LabelStore

DOCS = [
    ("DOC-1", "Public announcement", "The office cafeteria menu changes on Monday."),
    ("DOC-2", "Roadmap draft", "Internal only: quarterly roadmap draft, do not distribute."),
    ("DOC-3", "Vendor contacts", "Reach jane.doe@example.com or call 716-555-0142 for onboarding."),
    ("DOC-4", "Payment export", "Card 4111 1111 1111 1111 charged for the annual plan."),
    ("DOC-5", "HR record", "Employee SSN 123-45-6789 verified at hire."),
    ("DOC-6", "Deploy notes", "Rotate key sk-abcdefgh12345678 before the release window."),
]

OPS = [("DOC-4", "share-external"), ("DOC-5", "export"),
       ("DOC-3", "share-external"), ("DOC-3", "print"),
       ("DOC-1", "share-external"), ("DOC-6", "share-internal")]


def main() -> None:
    store = LabelStore()
    for doc_id, title, body in DOCS:
        store.add(doc_id, title, body)
    docs = store.scan_all()
    decisions = [store.check_share(d, op) for d, op in OPS]

    lines = ["Purview-style labeling + DLP demo (synthetic data)", ""]
    for doc in docs:
        sits = ",".join(sorted({f.sit for f in doc.findings})) or "none"
        lines.append(f"{doc.doc_id} {doc.title}: label={doc.label} sits={sits}")
    lines.append("")
    for d in decisions:
        lines.append(f"DLP {d.operation} on {d.label}: {d.action} ({d.rule})")
    lines.append("")
    lines.append(f"Label counts: {store.label_counts()}")
    report = "\n".join(lines) + "\n"
    print(report)
    with open("purview_report.txt", "w") as fh:
        fh.write(report)
    with open("purview_report.json", "w") as fh:
        json.dump({
            "documents": [{"id": d.doc_id, "label": d.label,
                           "sits": sorted({f.sit for f in d.findings})}
                          for d in docs],
            "dlp": [{"operation": d.operation, "label": d.label,
                     "action": d.action, "rule": d.rule} for d in decisions],
            "label_counts": store.label_counts(),
        }, fh, indent=2)


if __name__ == "__main__":
    main()
