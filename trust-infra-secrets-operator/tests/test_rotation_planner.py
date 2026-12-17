import pytest
from trust_infra.rotation_planner import (
    Credential, AccessGrant, rotation_plan, unused_grants, inventory_report)

def cred(name="svc/api", kind="api_key", age=10, storage="secrets_manager"):
    return Credential(name, kind, "svc", age, storage)

def test_default_max_age_by_kind():
    assert cred(kind="token").max_age_days == 30
    assert cred(kind="certificate").max_age_days == 365

def test_unknown_kind_rejected():
    with pytest.raises(ValueError):
        cred(kind="ssh_key")

def test_negative_age_rejected():
    with pytest.raises(ValueError):
        cred(age=-1)

def test_due_at_max_age():
    assert cred(age=90).due and not cred(age=89).due

def test_overdue_days():
    assert cred(age=120).overdue_days == 30
    assert cred(age=10).overdue_days == 0

def test_storage_risk_flagged_even_when_fresh():
    plan = rotation_plan([cred(age=1, storage="hardcoded")])
    assert [c.name for c in plan] == ["svc/api"]

def test_plan_orders_storage_risk_then_most_overdue():
    a = cred("a", age=200); b = cred("b", age=100, storage="plaintext_file")
    c = cred("c", age=150)
    assert [x.name for x in rotation_plan([a, b, c])] == ["b", "a", "c"]

def test_healthy_credentials_not_in_plan():
    assert rotation_plan([cred(age=5)]) == []

def test_unused_grants_never_and_stale():
    grants = [AccessGrant("s1", "k", None), AccessGrant("s2", "k", 120),
              AccessGrant("s3", "k", 5)]
    assert [g.service for g in unused_grants(grants)] == ["s1", "s2"]

def test_inventory_report_counts():
    creds = [cred("a", age=200), cred("b", kind="token", age=5),
             cred("c", kind="certificate", age=10, storage="hardcoded")]
    r = inventory_report(creds, [AccessGrant("s", "a", None)])
    assert r["total"] == 3 and r["due_for_rotation"] == ["a"]
    assert r["storage_risks"] == ["c"] and r["healthy"] == 1
    assert r["unused_grants"] == ["s->a"]
    assert r["by_kind"]["token"] == 1
