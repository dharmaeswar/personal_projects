"""End-to-end demo: submit claims, post remittances, reconcile, invoice.

Run: python run_demo.py
Then, in another shell: python -m rcm_billing.api  (listens on :8080)
"""

from rcm_billing.api import DEFAULT_FEE_SCHEDULE
from rcm_billing.phi import mask_member_id
from rcm_billing.service import RcmBillingService

CLAIMS = [
    {
        "claim_id": "CLM-1001",
        "member_id": "MBR-000123",
        "provider_id": "PROV-77",
        "payer_id": "PAYER-A",
        "service_date": "2026-11-20",
        "lines": [{"procedure_code": "99213", "units": 1, "charge_cents": 15000}],
    },
    {
        "claim_id": "CLM-1002",
        "member_id": "MBR-000456",
        "provider_id": "PROV-77",
        "payer_id": "PAYER-A",
        "service_date": "2026-11-21",
        "lines": [
            {"procedure_code": "99214", "units": 1, "charge_cents": 22000},
            {"procedure_code": "80053", "units": 1, "charge_cents": 12000},
        ],
    },
    {
        "claim_id": "CLM-1003",
        "member_id": "MBR-000789",
        "provider_id": "PROV-88",
        "payer_id": "PAYER-B",
        "service_date": "2026-11-22",
        "lines": [{"procedure_code": "99213", "units": 1, "charge_cents": 14000}],
    },
]

REMITTANCES = [
    # CLM-1001: paid in full at the allowed amount.
    {"claim_id": "CLM-1001", "paid_cents": 15000, "check_number": "CHK-9001"},
    # CLM-1002: underpaid — payer allowed 18000 + 9500 but paid 20000.
    {"claim_id": "CLM-1002", "paid_cents": 20000, "adjustment_reason": "CO-45 charge exceeds fee schedule", "check_number": "CHK-9002"},
    # CLM-1003: denied.
    {"claim_id": "CLM-1003", "paid_cents": 0, "denied": True, "adjustment_reason": "CO-16 claim lacks information", "check_number": "CHK-9003"},
    # Unmatched: no such claim on file.
    {"claim_id": "CLM-9999", "paid_cents": 5000, "check_number": "CHK-9004"},
]


def main() -> None:
    service = RcmBillingService(fee_schedule=list(DEFAULT_FEE_SCHEDULE))
    for claim in CLAIMS:
        view = service.submit_claim(claim)
        print(f"submitted {view['claim_id']} member {view['member_id']} -> {view['status']} "
              f"({view['total_charge_cents']} cents)")
    # Duplicate submission: same idempotency key, must be a no-op.
    service.submit_claim(CLAIMS[0])
    print(f"claims stored after duplicate submit: {len(service.store.claims)} (expect 3)")
    for rem in REMITTANCES:
        service.post_remittance(rem)
    report = service.reconciliation_report()
    print(f"billed={report.total_billed_cents} paid={report.total_paid_cents} "
          f"outstanding={report.total_outstanding_cents} exceptions={report.exception_count}")
    for entry in report.entries:
        print(f"  {entry.claim_id}: {entry.status.value} billed={entry.billed_cents} "
              f"paid={entry.paid_cents} {entry.reason}")
    print(f"unmatched remittances: {report.unmatched_remittances}")
    statement = service.generate_statement("CLM-1002", "patient")
    print(f"patient statement {statement['invoice_id']} for {statement['claim_id']}: "
          f"billed={statement['billed_cents']} allowed={statement['allowed_cents']} "
          f"paid={statement['paid_cents']} patient_owes={statement['patient_responsibility_cents']}")
    print(f"member id masked in output: {mask_member_id('MBR-000123')}")
    print(f"audit entries: {len(service.audit.entries())}, dead letters: {len(service.bus.dead_letter_queue)}")


if __name__ == "__main__":
    main()
