"""Run the full detection pipeline end to end.

1. Generate synthetic telemetry (seeded).
2. Normalize, quarantine bad rows, store in SQLite.
3. Evaluate all detection rules, dedupe findings, store them.
4. Auto-respond to high/critical findings (safe actions execute,
   destructive ones are held for approval).
5. Write detection_report.json and detection_results.db.
"""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from detection_engine import emulation, normalize, respond, rules, telemetry

HERE = Path(__file__).resolve().parent.parent  # project root
DB_PATH = HERE / "detection_results.db"
REPORT_PATH = HERE / "detection_report.json"


def run(seed: int = 42) -> dict:
    raw = telemetry.generate_all(seed)
    if DB_PATH.exists():
        DB_PATH.unlink()
    conn = sqlite3.connect(DB_PATH)
    normalize.init_db(conn)
    counts = normalize.load_events(conn, raw)
    events = normalize.fetch_events(conn)

    findings = rules.dedupe(rules.evaluate_all(events))
    for f in findings:
        conn.execute(
            "INSERT INTO findings VALUES (?,?,?,?,?,?,?,?)",
            (f["finding_id"], f["rule_id"], f["severity"], f["actor"],
             f["asset"], f["ts"], f["summary"],
             json.dumps(f["evidence"], sort_keys=True)))
    conn.commit()

    actions = []
    for f in findings:
        actions.extend(respond.auto_respond(conn, f))

    emulation_results = emulation.run_all()
    coverage = emulation.validate_full_dataset()

    by_rule: dict[str, int] = {}
    for f in findings:
        by_rule[f["rule_id"]] = by_rule.get(f["rule_id"], 0) + 1

    report = {
        "events_generated": len(raw),
        "events_stored": counts["stored"],
        "events_quarantined": counts["quarantined"],
        "duplicates": counts["duplicates"],
        "findings": len(findings),
        "findings_by_rule": by_rule,
        "actions": [
            {"action_type": a["action_type"], "status": a["status"],
             "finding_id": a["finding_id"]} for a in actions
        ],
        "emulation": [
            {k: v for k, v in r.items() if k != "findings"}
            for r in emulation_results
        ],
        "emulation_all_passed": all(r["passed"] for r in emulation_results),
        "rules_with_no_finding_in_dataset": coverage["rules_with_no_finding"],
        "findings_detail": [
            {"finding_id": f["finding_id"], "rule_id": f["rule_id"],
             "severity": f["severity"], "actor": f["actor"],
             "summary": f["summary"]} for f in findings
        ],
    }
    REPORT_PATH.write_text(json.dumps(report, indent=2))
    conn.close()
    return report


if __name__ == "__main__":
    report = run()
    print(json.dumps(report, indent=2))
