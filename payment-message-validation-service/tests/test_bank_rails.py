"""Bank-rails origination ledger tests (Block Bank Rails update).

Synthetic routing/account numbers only. 021000021 is a well-known
example ABA routing number that passes the 3-7-1 checksum.
"""

import pytest

from paymsg.bank_rails import (
    AccountLinkVerification,
    BankRailsError,
    OriginationLedger,
    TransferInstruction,
    build_batch,
    reconcile_ack,
)

ROUTING = "021000021"
ACCOUNT = "123456789"


def credit(cents=150_00, **kw):
    return TransferInstruction("credit", cents, ROUTING, ACCOUNT, **kw)


def settled_transfer(ledger, key="k1", cents=150_00):
    t = ledger.submit(credit(cents), key)
    ledger.mark_sent([t.transfer_id], "BATCH-1")
    ledger.settle(t.transfer_id)
    return t


def test_submit_creates_pending_transfer():
    ledger = OriginationLedger()
    t = ledger.submit(credit(), "k1")
    assert t.status == "PENDING"
    assert ledger.pending() == [t]


def test_idempotent_replay_returns_original_and_moves_no_new_money():
    ledger = OriginationLedger()
    first = ledger.submit(credit(), "k1")
    replay = ledger.submit(credit(), "k1")
    assert replay.transfer_id == first.transfer_id
    assert len(ledger.pending()) == 1


def test_idempotency_key_reuse_with_different_payload_conflicts():
    ledger = OriginationLedger()
    ledger.submit(credit(150_00), "k1")
    with pytest.raises(BankRailsError, match="different payload"):
        ledger.submit(credit(151_00), "k1")


def test_validation_rejects_bad_routing_amount_and_account():
    ledger = OriginationLedger()
    with pytest.raises(BankRailsError, match="ABA"):
        ledger.submit(TransferInstruction("credit", 100, "021000022", ACCOUNT), "a")
    with pytest.raises(BankRailsError, match="positive"):
        ledger.submit(credit(0), "b")
    with pytest.raises(BankRailsError, match="integer"):
        ledger.submit(TransferInstruction("credit", 10.5, ROUTING, ACCOUNT), "c")
    with pytest.raises(BankRailsError, match="account_number"):
        ledger.submit(TransferInstruction("credit", 100, ROUTING, "12"), "d")
    with pytest.raises(BankRailsError, match="idempotency_key"):
        ledger.submit(credit(), "")


def test_lifecycle_pending_sent_settled_and_illegal_transitions_raise():
    ledger = OriginationLedger()
    t = ledger.submit(credit(), "k1")
    with pytest.raises(BankRailsError, match="not a legal transition"):
        ledger.settle(t.transfer_id)          # cannot settle before sent
    ledger.mark_sent([t.transfer_id], "BATCH-1")
    assert t.batch_id == "BATCH-1"
    ledger.settle(t.transfer_id)
    assert t.status == "SETTLED"
    with pytest.raises(BankRailsError, match="not a legal transition"):
        ledger.mark_sent([t.transfer_id], "BATCH-2")   # never sent twice


def test_bank_return_records_reason_and_is_terminal():
    ledger = OriginationLedger()
    t = settled_transfer(ledger)
    ledger.apply_return(t.transfer_id, "R01")
    assert t.status == "RETURNED"
    assert t.return_code == "R01"
    with pytest.raises(BankRailsError, match="unknown return code"):
        ledger.apply_return(t.transfer_id, "X99")
    with pytest.raises(BankRailsError, match="not a legal transition"):
        ledger.settle(t.transfer_id)


def test_reversal_creates_one_offsetting_entry_and_replays_safely():
    ledger = OriginationLedger()
    t = settled_transfer(ledger)
    reversal = ledger.reverse(t.transfer_id, "rev-1")
    assert reversal.instruction.direction == "debit"
    assert reversal.instruction.amount_cents == t.instruction.amount_cents
    assert reversal.reversal_of == t.transfer_id
    assert t.status == "REVERSED"
    assert ledger.reverse(t.transfer_id, "rev-1").transfer_id == reversal.transfer_id
    with pytest.raises(BankRailsError, match="already reversed"):
        ledger.reverse(t.transfer_id, "rev-2")


def test_reversal_requires_settled_transfer():
    ledger = OriginationLedger()
    t = ledger.submit(credit(), "k1")
    with pytest.raises(BankRailsError, match="only a SETTLED"):
        ledger.reverse(t.transfer_id, "rev-1")


def test_batch_control_totals_and_hash():
    ledger = OriginationLedger()
    a = ledger.submit(credit(150_00), "a")
    b = ledger.submit(TransferInstruction("debit", 40_00, ROUTING, ACCOUNT), "b")
    batch = build_batch("BATCH-1", [a, b])
    assert batch.entry_count == 2
    assert batch.credit_total_cents == 150_00
    assert batch.debit_total_cents == 40_00
    assert batch.hash_total == 2 * int(ROUTING[:8])
    lines = batch.render().strip().split("\n")
    assert lines[0].startswith("H")
    assert lines[-1].startswith("T000002")
    with pytest.raises(BankRailsError, match="empty batch"):
        build_batch("BATCH-2", [])


def test_ack_reconciliation_clean_and_breaks():
    ledger = OriginationLedger()
    a = ledger.submit(credit(150_00), "a")
    b = ledger.submit(credit(40_00), "b")
    batch = build_batch("BATCH-1", [a, b])
    clean = reconcile_ack(batch, [a, b],
                          [(a.transfer_id, 150_00), (b.transfer_id, 40_00)])
    assert clean["clean"] is True
    broken = reconcile_ack(batch, [a, b],
                           [(a.transfer_id, 149_00), ("TRF-999999", 1)])
    assert broken["clean"] is False
    assert broken["amount_mismatches"] == [(a.transfer_id, 150_00, 149_00)]
    assert broken["missing_in_ack"] == [b.transfer_id]
    assert broken["unexpected_in_ack"] == ["TRF-999999"]


def test_totals_account_by_status_and_direction():
    ledger = OriginationLedger()
    settled_transfer(ledger, "k1", 150_00)
    ledger.submit(TransferInstruction("debit", 40_00, ROUTING, ACCOUNT), "k2")
    totals = ledger.totals()
    assert totals[("SETTLED", "credit")] == 150_00
    assert totals[("PENDING", "debit")] == 40_00


def test_account_link_micro_deposit_verification():
    link = AccountLinkVerification(ROUTING, ACCOUNT, (7, 13))
    assert link.confirm((7, 12)) is False
    assert link.verified is False
    assert link.confirm((13, 7)) is True      # order does not matter
    assert link.verified is True
    assert link.confirm((1, 2)) is True       # stays verified


def test_account_link_locks_after_max_attempts():
    link = AccountLinkVerification(ROUTING, ACCOUNT, (7, 13), max_attempts=3)
    for _ in range(3):
        assert link.confirm((1, 2)) is False
    assert link.locked is True
    with pytest.raises(BankRailsError, match="locked"):
        link.confirm((7, 13))


def test_account_link_rejects_bad_inputs():
    with pytest.raises(BankRailsError, match="ABA"):
        AccountLinkVerification("021000022", ACCOUNT, (7, 13))
    with pytest.raises(BankRailsError, match="micro-deposits"):
        AccountLinkVerification(ROUTING, ACCOUNT, (7, 150))
