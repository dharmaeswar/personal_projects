"""End-to-end DLP demo.

Seeds a small batch of synthetic in-line traffic (API calls, uploads,
downloads), inspects each request with the default DLP policy, and
writes ``dlp_report.txt`` and ``dlp_report.json`` next to this file.

All traffic is synthetic and seeded in this file. Nothing here touches
a real network, proxy, gateway, or customer — the requests, payloads
and secrets are hand-written examples run in memory as a local
simulation.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from governance.dlp import DEFAULT_POLICY, TrafficRequest, inspect_traffic  # noqa: E402

# Synthetic traffic: a mix of clean requests and ones carrying sensitive
# data. Card numbers are well-known test numbers, never real accounts.
TRAFFIC = [
    TrafficRequest("req-001", "GET", "/api/v1/status", "ok", "ingress"),
    TrafficRequest("req-002", "POST", "/api/v1/payments",
                   '{"amount": 49.99, "card": "4111 1111 1111 1111", '
                   '"name": "Test User"}', "egress"),
    TrafficRequest("req-003", "POST", "/api/v1/upload",
                   "Q3 product roadmap — proprietary, internal only. "
                   "Do not distribute outside the team.", "egress"),
    TrafficRequest("req-004", "POST", "/api/v1/support",
                   "Patient MRN: AB123456 — diagnosis discussed, "
                   "prescription refill requested.", "egress"),
    TrafficRequest("req-005", "POST", "/api/v1/deploy",
                   "config updated, deploy key sk-abcdefgh12345678 "
                   "rotated for staging", "egress"),
    TrafficRequest("req-006", "GET", "/api/v1/docs",
                   "weekly status update, no attachments", "ingress"),
    TrafficRequest("req-007", "POST", "/api/v1/hr",
                   "employee ssn 123-45-6789 on file for payroll", "egress"),
    TrafficRequest("req-008", "GET", "/api/v1/reports",
                   "reach the team at support@example.com", "ingress"),
]


def main() -> None:
    verdicts, summary = inspect_traffic(TRAFFIC, DEFAULT_POLICY)

    lines = [
        "DLP inline inspection report (synthetic traffic)",
        "=================================================",
        "",
        "Policy: %s (block threshold %.2f)" % (DEFAULT_POLICY.name, DEFAULT_POLICY.block_threshold),
        "",
        "Requests inspected: %d" % summary.requests,
        "Bytes scanned: %d" % summary.bytes_scanned,
        "Findings: %d" % summary.findings,
        "Findings by category: %s" % (summary.by_category,),
        "Verdicts by action: %s" % (summary.by_action,),
        "Blocked: %d | Redacted: %d | Quarantined: %d"
        % (summary.blocked, summary.redacted, summary.quarantined),
        "Avg scan time: %.3f ms | Max scan time: %.3f ms"
        % (summary.avg_scan_ms, summary.max_scan_ms),
        "",
        "Per-request verdicts:",
    ]
    for request, verdict in zip(TRAFFIC, verdicts):
        lines.append(
            "- %s %s %s -> %s (score %.2f, %s, %d finding(s), %.3f ms)"
            % (request.request_id, request.method, request.path,
               verdict.action, verdict.score, verdict.label,
               len(verdict.findings), verdict.scan_ms)
        )
        for finding in verdict.findings:
            lines.append(
                "    * %s [%s, %s, confidence %.2f] evidence %s"
                % (finding.detector, finding.category, finding.sensitivity,
                   finding.confidence, finding.evidence)
            )
    lines.append("")
    lines.append("All traffic is synthetic. Card numbers are test numbers; "
                 "no real customer data was scanned.")

    report_txt = "\n".join(lines) + "\n"
    report = {
        "policy": DEFAULT_POLICY.name,
        "requests": summary.requests,
        "bytes_scanned": summary.bytes_scanned,
        "findings": summary.findings,
        "by_category": summary.by_category,
        "by_action": summary.by_action,
        "blocked": summary.blocked,
        "redacted": summary.redacted,
        "quarantined": summary.quarantined,
        "avg_scan_ms": summary.avg_scan_ms,
        "max_scan_ms": summary.max_scan_ms,
        "verdicts": [
            {
                "request_id": req.request_id,
                "method": req.method,
                "path": req.path,
                "action": verdict.action,
                "score": verdict.score,
                "label": verdict.label,
                "findings": [
                    {
                        "detector": f.detector,
                        "category": f.category,
                        "sensitivity": f.sensitivity,
                        "confidence": f.confidence,
                        "evidence": f.evidence,
                    }
                    for f in verdict.findings
                ],
            }
            for req, verdict in zip(TRAFFIC, verdicts)
        ],
    }

    here = Path(__file__).resolve().parent
    (here / "dlp_report.txt").write_text(report_txt, encoding="utf-8")
    (here / "dlp_report.json").write_text(
        json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(report_txt)


if __name__ == "__main__":
    main()
