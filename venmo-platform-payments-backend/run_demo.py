"""End-to-end demo: register two users, verify one, fund, send, request,
refund — and show the idempotency replay and a blocked payment.

Usage: python3 run_demo.py
"""
import json

from venmo.analytics import product_summary
from venmo.payments import PaymentService


def main() -> None:
    svc = PaymentService()
    alice = svc.identities.register("Alice Demo", "alice@example.com", "+17165550101")
    bob = svc.identities.register("Bob Demo", "bob@example.com", "+17165550102")
    svc.identities.verify(alice.user_id, ["drivers_license", "ssn_last4"])
    svc.ledger.fund(alice.user_id, "1000.00", "demo-topup")
    svc.ledger.fund(bob.user_id, "50.00", "demo-topup")

    p1 = svc.send(alice.user_id, bob.user_id, "120.00", note="concert tickets",
                  idempotency_key="demo-1")
    replay = svc.send(alice.user_id, bob.user_id, "120.00", note="concert tickets",
                      idempotency_key="demo-1")
    req = svc.request_money(bob.user_id, alice.user_id, "25.00", note="coffee")
    p2 = svc.approve_request(req.request_id, idempotency_key="demo-2")
    svc.refund(p2.payment_id)

    blocked = None
    try:
        svc.send(alice.user_id, "usr_blocked_001", "10.00", idempotency_key="demo-3")
    except ValueError as exc:
        blocked = str(exc)

    # Drain the event bus with a consumer group, like a ledger writer would.
    consumed = []
    svc.bus.consume("payment.completed", "demo-ledger-writer", consumed.append)

    report = {
        "users": {"alice": alice.user_id, "bob": bob.user_id,
                  "alice_level": alice.level},
        "balances": {
            "alice": str(svc.balance(alice.user_id)),
            "bob": str(svc.balance(bob.user_id)),
        },
        "payments": {
            "first_send": p1.payment_id,
            "idempotent_replay_same_id": replay.payment_id == p1.payment_id,
            "request_approved_then_refunded": p2.payment_id,
        },
        "blocked_payment_error": blocked,
        "events": {
            "payment.created": svc.bus.topic_size("payment.created"),
            "payment.completed": svc.bus.topic_size("payment.completed"),
            "payment.failed": svc.bus.topic_size("payment.failed"),
            "consumed_by_demo_group": len(consumed),
            "dead_letter": len(svc.bus.dead_letter),
        },
        "cache": {"hits": svc.cache.hits, "misses": svc.cache.misses,
                  "hit_rate": round(svc.cache.hit_rate(), 2)},
        "ledger_invariant_holds": svc.ledger.check_invariant(),
        "audit_chain_valid": svc.compliance.verify_chain(),
        "analytics": product_summary(svc),
        "observability": svc.obs.summary(),
    }
    print(json.dumps(report, indent=2))
    with open("demo_report.json", "w", encoding="utf-8") as fh:
        json.dump(report, fh, indent=2)


if __name__ == "__main__":
    main()
