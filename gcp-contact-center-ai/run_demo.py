"""End-to-end demo: authenticate, check a claim, check billing, escalate.

Run:  python run_demo.py
"""

from contact_ai.auth import AuthService
from contact_ai.service import ContactCenterService


def main() -> None:
    service = ContactCenterService()
    auth = service.auth

    print("== 1. Unauthenticated claim question -> identity check ==")
    print(service.handle_turn("What is the status of my claim?").reply)

    print("\n== 2. Authenticate as Ada Lovelace (M-1002451) ==")
    session = auth.authenticate("M-1002451", "1962-04-17", "4821")
    print(f"Session issued for {session.member_id}, "
          f"expires in 15 minutes.")

    print("\n== 3. Claim status flow ==")
    print(service.handle_turn("What is the status of my claim?",
                              session.token).reply)
    print(service.handle_turn("CLM-204207", session.token).reply)

    print("\n== 4. Billing ==")
    print(service.handle_turn("How much is my premium?",
                              session.token).reply)

    print("\n== 5. Coverage (no workflow needed) ==")
    print(service.handle_turn("Is physical therapy covered?",
                              session.token).reply)

    print("\n== 6. Unclear message -> fallback + escalation ==")
    print(service.handle_turn("asdf qwer zxcv", session.token).reply)

    print("\n== 7. Analytics (BigQuery-shaped rows) ==")
    print(f"Turns recorded: {len(service.analytics.rows)}")
    print(f"Intent counts: {service.analytics.intent_counts()}")
    print(f"Escalation rate: {service.analytics.escalation_rate()}")
    print(f"Mean turn latency: "
          f"{service.metrics.mean_latency_ms('turn_latency')} ms")
    print(f"Errors logged: {len(service.logger.errors())}")


if __name__ == "__main__":
    main()
