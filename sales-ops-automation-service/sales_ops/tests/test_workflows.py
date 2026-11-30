import pytest

from sales_ops.crm import CrmStore
from sales_ops.workflows import AuditLog, transition


def _opp(stage="prospecting"):
    store = CrmStore()
    acc = store.create_account(name="Acme", industry="Health", state="CT",
                               segment="midmarket", owner_email="o@e.com")
    return store.create_opportunity(account_id=acc.id, name="Deal", stage=stage,
                                    amount="10000", close_date="2027-03-01",
                                    owner_email="o@e.com")


def test_forward_transition_and_audit_trail():
    opp = _opp()
    audit = AuditLog()
    transition(opp, "qualification", actor="rep@example.com", audit=audit)
    assert opp.stage == "qualification"
    entries = audit.for_aggregate(opp.id)
    assert len(entries) == 1
    assert entries[0]["detail"] == "prospecting -> qualification"
    assert entries[0]["actor"] == "rep@example.com"


def test_skipped_stage_rejected():
    opp = _opp()
    with pytest.raises(ValueError, match="cannot move"):
        transition(opp, "proposal", actor="x", audit=AuditLog())


def test_closed_is_terminal():
    opp = _opp(stage="negotiation")
    audit = AuditLog()
    transition(opp, "closed_won", actor="x", audit=audit)
    with pytest.raises(ValueError, match="terminal"):
        transition(opp, "closed_lost", actor="x", audit=audit)


def test_lost_from_any_open_stage():
    for stage in ("prospecting", "qualification", "proposal"):
        opp = _opp(stage=stage)
        transition(opp, "closed_lost", actor="x", audit=AuditLog())
        assert opp.stage == "closed_lost"


def test_unknown_stage_rejected():
    with pytest.raises(ValueError, match="unknown stage"):
        transition(_opp(), "celebrating", actor="x", audit=AuditLog())
