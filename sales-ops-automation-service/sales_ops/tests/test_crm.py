import pytest

from sales_ops.crm import CrmStore


def _store_with_deal():
    store = CrmStore()
    acc = store.create_account(name="Acme Health", industry="Health benefits",
                               state="CT", segment="enterprise",
                               owner_email="ops@example.com")
    opp = store.create_opportunity(account_id=acc.id, name="Acme renewal",
                                   stage="proposal", amount="120000",
                                   close_date="2027-02-01",
                                   owner_email="ops@example.com")
    return store, acc, opp


def test_duplicate_account_name_rejected():
    store, _, _ = _store_with_deal()
    with pytest.raises(ValueError):
        store.create_account(name="acme health", industry="X", state="CT",
                             segment="smb", owner_email="o@e.com")


def test_opportunity_needs_existing_account():
    store = CrmStore()
    with pytest.raises(KeyError):
        store.create_opportunity(account_id="ACC-9999", name="Ghost deal",
                                 stage="prospecting", amount="1000",
                                 close_date="2027-01-01", owner_email="o@e.com")


def test_query_filters_and_field_selection():
    store, acc, _ = _store_with_deal()
    store.create_opportunity(account_id=acc.id, name="Small pilot",
                             stage="prospecting", amount="5000",
                             close_date="2027-01-15", owner_email="o@e.com")
    rows = store.query_opportunities(stage="proposal")
    assert [r["name"] for r in rows] == ["Acme renewal"]
    rows = store.query_opportunities(min_amount="50000", fields=["name", "amount"])
    assert rows == [{"name": "Acme renewal", "amount": "120000"}] or \
        all(set(r) == {"name", "amount"} for r in rows)
    assert len(rows) == 1
    with pytest.raises(ValueError):
        store.query_opportunities(fields=["nonexistent_field"])


def test_quote_and_task_creation():
    store, _, opp = _store_with_deal()
    quote = store.create_quote(opportunity_id=opp.id, lines=[
        {"description": "Licences", "quantity": 5, "unit_price": "2000"},
    ])
    assert str(quote.total) == "10000"
    task = store.create_task(opportunity_id=opp.id, kind="call",
                             title="Confirm decision makers",
                             assignee_email="rep@example.com")
    assert task in store.tasks_for(opp.id)
    with pytest.raises(KeyError):
        store.get_quote("QTE-9999")
