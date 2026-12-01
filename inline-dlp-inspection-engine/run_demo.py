"""End-to-end demo: seeded synthetic HTTP traffic through the DLP engine.

All bodies are synthetic examples written for this demo. The card number
is the standard test number 4111...; the SSN, MRN, and API key are made
up. Nothing here is real customer data.
"""

from __future__ import annotations

from dlp.engine import Engine, InspectionRequest

TRAFFIC = [
    InspectionRequest(
        request_id="req-001", direction="upload", method="POST",
        path="/upload/expenses",
        body=("Expense report Q3. Employee paid with credit card "
              "4111 1111 1111 1111 for the team dinner. "
              "Card number is on file for reimbursement.")),
    InspectionRequest(
        request_id="req-002", direction="download", method="GET",
        path="/files/patient-summary.txt",
        body=("Patient summary. MRN 1234567. Diagnosis: follow-up visit, "
              "prescription renewed. Medical record attached for the "
              "care team.")),
    InspectionRequest(
        request_id="req-003", direction="upload", method="POST",
        path="/upload/contacts",
        body=("Team contacts: jane.doe@example.com, phone 716-907-5982. "
              "Reach out for the offsite planning.")),
    InspectionRequest(
        request_id="req-004", direction="upload", method="POST",
        path="/deploy/config",
        body=("Deploy config. api_key = \"sk-abcdefghij1234567890\" "
              "for the staging environment.")),
    InspectionRequest(
        request_id="req-005", direction="download", method="GET",
        path="/blog/launch-notes",
        body=("Launch notes: the new dashboard ships Monday. "
              "See the changelog for details.")),
]

# A 6 MB body is over the 5 MB default limit: shows the failure mode.
OVERSIZE = InspectionRequest(
    request_id="req-006", direction="upload", method="POST",
    path="/upload/archive", body="x" * (6 * 1024 * 1024))


def main() -> None:
    engine = Engine()
    print("Inline DLP Inspection Engine — demo")
    print("=" * 60)
    for req in TRAFFIC:
        result = engine.inspect(req)
        print(f"{result.request_id} {req.direction:8s} {req.path}")
        print(f"  -> {result.action} (rule: {result.rule_name}) "
              f"label={result.label} score={result.score} "
              f"findings={result.findings_count} "
              f"latency={result.latency_ms}ms")
        if result.redacted_body is not None:
            print(f"  redacted: {result.redacted_body[:120]}")
    result = engine.inspect(OVERSIZE)
    print(f"{OVERSIZE.request_id} oversize body (6 MB, limit 5 MB)")
    print(f"  -> {result.action} (rule: {result.rule_name})")
    print()
    print("Metrics summary:")
    for key, value in engine.metrics.summary().items():
        print(f"  {key}: {value}")
    print()
    print("Prometheus exposition:")
    print(engine.metrics.render_prometheus())


if __name__ == "__main__":
    main()
