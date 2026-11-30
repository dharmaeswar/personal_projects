from sales_ops.crm import CrmStore
from sales_ops.pipeline import ingest, reconcile


def _records():
    return [
        {"external_id": "EXT-1", "account_name": "Acme Health", "name": "Acme renewal",
         "stage": "proposal", "amount": "120000", "close_date": "2027-02-01",
         "industry": "Health benefits", "state": "CT", "segment": "enterprise"},
        {"external_id": "EXT-2", "account_name": "Beta Corp", "name": "Beta pilot",
         "stage": "prospecting", "amount": "8000", "close_date": "2027-01-15"},
        # duplicate external id: skipped, not double-loaded
        {"external_id": "EXT-1", "account_name": "Acme Health", "name": "Acme renewal",
         "stage": "proposal", "amount": "120000", "close_date": "2027-02-01"},
        # bad row: missing amount and unknown stage — reported, batch continues
        {"external_id": "EXT-3", "account_name": "Gamma", "name": "Gamma deal",
         "stage": "dreaming", "close_date": "2027-04-01"},
    ]


def test_ingest_creates_dedupes_and_reports_errors():
    store = CrmStore()
    report = ingest(_records(), store, owner_email="ops@example.com")
    assert report.created == 2
    assert report.skipped_duplicates == 1
    assert len(report.errors) == 1
    assert report.errors[0]["external_id"] == "EXT-3"
    assert len(store.opportunities) == 2


def test_ingest_twice_updates_instead_of_duplicating():
    store = CrmStore()
    ingest(_records()[:2], store, owner_email="ops@example.com")
    report = ingest([{
        "external_id": "EXT-1", "account_name": "Acme Health", "name": "Acme renewal",
        "stage": "proposal", "amount": "135000", "close_date": "2027-03-01"}],
        store, owner_email="ops@example.com")
    assert report.updated == 1 and report.created == 0
    assert len(store.opportunities) == 2
    opp = next(o for o in store.opportunities.values() if o.name == "Acme renewal")
    assert str(opp.amount) == "135000"


def test_reconcile_names_every_gap():
    store = CrmStore()
    ingest(_records()[:2], store, owner_email="ops@example.com")
    # stale the CRM amount, then compare against a changed source
    opp = next(o for o in store.opportunities.values() if o.name == "Beta pilot")
    opp.amount = opp.amount  # unchanged: no stale finding for Beta
    source = [
        {"external_id": "EXT-1", "name": "Acme renewal", "amount": "999999"},
        {"external_id": "EXT-2", "name": "Beta pilot", "amount": "8000"},
        {"external_id": "EXT-9", "name": "Never synced deal", "amount": "1000"},
    ]
    findings = reconcile(store, source)
    assert findings["missing_in_crm"] == ["EXT-9"]
    assert [f["opportunity"] for f in findings["stale_amounts"]] == ["Acme renewal"]
    assert findings["orphan_opportunities"] == []


def test_reconcile_flags_orphans():
    store = CrmStore()
    ingest(_records()[:2], store, owner_email="ops@example.com")
    findings = reconcile(store, [])
    assert sorted(findings["orphan_opportunities"]) == ["Acme renewal", "Beta pilot"]
