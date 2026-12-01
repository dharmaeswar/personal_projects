"""Demo runner: ingest two synthetic claims and print the workflow output."""

from datetime import date

from payments_ai.claims import Claim
from payments_ai.events import EventLog
from payments_ai.service import adjudicate_claim, process_claim
from payments_ai.store import ClaimStore


def main() -> None:
    store, events = ClaimStore(), EventLog()
    claims = [
        Claim(
            claim_id="CLM-0001", member_id="MBR-100", provider_npi="1234567890",
            payer_id="PAYER-A", procedure_code="27447", diagnosis_code="M17.0",
            place_of_service="22", billed_amount=28450.00,
            service_date=date(2026, 11, 2), submitted_date=date(2026, 11, 9),
            prior_auth=False,
        ),
        Claim(
            claim_id="CLM-0002", member_id="MBR-101", provider_npi="1234567890",
            payer_id="PAYER-A", procedure_code="99213", diagnosis_code="M54.5",
            place_of_service="11", billed_amount=185.00,
            service_date=date(2026, 11, 3), submitted_date=date(2026, 11, 4),
            prior_auth=False,
        ),
    ]
    for claim in claims:
        result = process_claim(claim, store, events)
        print(f"{claim.claim_id}: risk {result['denial_risk']:.0%} "
              f"({result['risk_band']}) drivers={result['drivers']}")
        print("  Explanation:", result["explanation"])
        print("  Evaluation passed:", result["evaluation"]["passed"])
    adjudicate_claim("CLM-0001", approved=False,
                     reason="Missing prior authorization", store=store,
                     events=events)
    print("Events published:")
    for topic in ("claims.received.v1", "claims.scored.v1",
                  "claims.explained.v1", "claims.adjudicated.v1"):
        print(f"  {topic}: {events.topic_size(topic)}")


if __name__ == "__main__":
    main()
