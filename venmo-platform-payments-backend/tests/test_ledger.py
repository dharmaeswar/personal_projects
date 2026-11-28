import pytest
from decimal import Decimal

from venmo.ledger import Ledger


@pytest.fixture
def ledger():
    led = Ledger()
    led.fund("alice", "500.00", "bank-topup-1")
    led.fund("bob", "100.00", "bank-topup-2")
    return led


def test_fund_sets_balance(ledger):
    assert ledger.balance("alice") == Decimal("500.00")


def test_fund_rejects_non_positive(ledger):
    with pytest.raises(ValueError, match="positive"):
        ledger.fund("alice", "0.00", "x")


def test_transfer_moves_money(ledger):
    ledger.transfer("alice", "bob", "120.50", "pay-1")
    assert ledger.balance("alice") == Decimal("379.50")
    assert ledger.balance("bob") == Decimal("220.50")


def test_transfer_posts_debit_and_credit(ledger):
    debit, credit = ledger.transfer("alice", "bob", "10.00", "pay-2")
    assert debit.kind == "debit" and credit.kind == "credit"
    assert debit.amount == credit.amount == Decimal("10.00")
    assert debit.reference == credit.reference == "pay-2"


def test_transfer_rejects_insufficient_funds(ledger):
    with pytest.raises(ValueError, match="insufficient funds"):
        ledger.transfer("bob", "alice", "100.01", "pay-3")
    assert ledger.balance("bob") == Decimal("100.00")  # nothing posted


def test_transfer_rejects_self_transfer(ledger):
    with pytest.raises(ValueError, match="must differ"):
        ledger.transfer("alice", "alice", "10.00", "pay-4")


def test_double_entry_invariant(ledger):
    ledger.transfer("alice", "bob", "50.00", "pay-5")
    ledger.transfer("bob", "alice", "25.00", "pay-6")
    assert ledger.check_invariant() is True


def test_sent_total(ledger):
    ledger.transfer("alice", "bob", "50.00", "pay-7")
    ledger.transfer("alice", "bob", "25.00", "pay-8")
    assert ledger.sent_total("alice") == Decimal("75.00")
    assert ledger.sent_total("bob") == Decimal("0.00")
