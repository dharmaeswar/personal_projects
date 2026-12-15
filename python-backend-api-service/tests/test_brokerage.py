"""Brokerage/incentives/identity module tests (Robinhood SWE II Backend)."""
from decimal import Decimal

from payments_api.brokerage import (
    Campaign, EventLog, IdentityCheck, RewardsEngine, run_consumer,
)

CAMPAIGNS = {
    "deposit_match": Campaign("deposit_match", Decimal("0.01"),
                              Decimal("500"), Decimal("100")),
}
VERIFIED = IdentityCheck("acct-1", "verified", 0.05)


def engine():
    return RewardsEngine(dict(CAMPAIGNS))


def deposit(log, key="evt-1", amount="10000", account="acct-1"):
    return log.produce("deposits", key, {
        "type": "net_deposit", "account_id": account,
        "campaign": "deposit_match", "amount": amount})


def test_event_log_partitions_by_key_and_offsets():
    log = EventLog(partitions=4)
    a1 = log.produce("deposits", "acct-1", {"type": "net_deposit"})
    a2 = log.produce("deposits", "acct-1", {"type": "net_deposit"})
    assert a1.partition == a2.partition          # same key, same partition
    assert (a1.offset, a2.offset) == (0, 1)      # ordered within partition


def test_consumer_lag_and_commit():
    log = EventLog()
    deposit(log, "evt-1")
    deposit(log, "evt-2")
    assert log.lag("rewards", "deposits") == 2
    run_consumer(log, "rewards", "deposits", engine(), {"acct-1": VERIFIED})
    assert log.lag("rewards", "deposits") == 0


def test_reward_issued_at_match_rate():
    log = EventLog()
    reward = engine().process_event(deposit(log), VERIFIED)
    assert reward.amount == Decimal("100.00")    # 1% of $10,000
    assert "1% match" in reward.reason


def test_redelivery_replays_without_double_pay():
    log = EventLog()
    eng = engine()
    event = deposit(log)
    first = eng.process_event(event, VERIFIED)
    second = eng.process_event(event, VERIFIED)  # at-least-once redelivery
    assert second.reward_id == first.reward_id
    assert eng.total_issued("acct-1", "deposit_match") == Decimal("100.00")


def test_per_account_cap_enforced():
    log = EventLog()
    eng = engine()
    big = eng.process_event(deposit(log, "evt-1", "100000"), VERIFIED)
    assert big.amount == Decimal("500")          # capped, not $1,000
    assert eng.process_event(deposit(log, "evt-2", "10000"),
                             VERIFIED) is None   # cap exhausted


def test_identity_gate_blocks_unverified_kyc():
    log = EventLog()
    pending = IdentityCheck("acct-1", "pending", 0.05)
    assert engine().process_event(deposit(log), pending) is None


def test_identity_gate_blocks_fraud_and_sanctions():
    log = EventLog()
    fraud = IdentityCheck("acct-1", "verified", 0.95)
    sanctions = IdentityCheck("acct-1", "verified", 0.01, sanctions_hit=True)
    assert engine().process_event(deposit(log, "e1"), fraud) is None
    assert engine().process_event(deposit(log, "e2"), sanctions) is None


def test_below_minimum_deposit_no_reward():
    log = EventLog()
    assert engine().process_event(deposit(log, amount="50"),
                                  VERIFIED) is None


def test_non_deposit_events_ignored():
    log = EventLog()
    event = log.produce("deposits", "evt-9", {"type": "login",
                                              "account_id": "acct-1"})
    assert engine().process_event(event, VERIFIED) is None


def test_end_to_end_consumer_mixed_stream():
    log = EventLog()
    deposit(log, "evt-1", "20000")                       # -> $200
    deposit(log, "evt-2", "20000", account="acct-2")     # KYC pending
    deposit(log, "evt-3", "5000")                        # -> $50
    identities = {"acct-1": VERIFIED,
                  "acct-2": IdentityCheck("acct-2", "pending", 0.1)}
    rewards = run_consumer(log, "rewards", "deposits", engine(), identities)
    assert sorted(str(r.amount) for r in rewards) == ["200.00", "50.00"]
    assert log.lag("rewards", "deposits") == 0
