"""End-to-end demo of the sales-ops automation service on synthetic data."""
from sales_ops.api import SalesOpsApi
from sales_ops.automation import draft_next_best_action, validate_ai_output
from sales_ops.pipeline import ingest, reconcile
from sales_ops.workflows import transition


def main():
    service = SalesOpsApi()
    store = service.store

    # 1. Sync opportunities from the core enterprise system.
    records = [
        {"external_id": "EXT-1", "account_name": "Acme Health", "name": "Acme renewal",
         "stage": "proposal", "amount": "120000", "close_date": "2027-02-01",
         "industry": "Health benefits", "state": "CT", "segment": "enterprise"},
        {"external_id": "EXT-2", "account_name": "Beta Corp", "name": "Beta pilot",
         "stage": "prospecting", "amount": "8000", "close_date": "2027-01-15"},
        {"external_id": "EXT-3", "account_name": "Gamma Group", "name": "Gamma rollout",
         "stage": "qualification", "amount": "45000", "close_date": "2027-03-01"},
        {"external_id": "EXT-1", "account_name": "Acme Health", "name": "Acme renewal",
         "stage": "proposal", "amount": "120000", "close_date": "2027-02-01"},
        {"external_id": "EXT-4", "account_name": "Delta", "name": "Delta deal",
         "stage": "dreaming", "amount": "100", "close_date": "2027-01-01"},
    ]
    report = ingest(records, store, owner_email="ops@example.com")
    print(f"Sync: {report.created} created, {report.updated} updated, "
          f"{report.skipped_duplicates} duplicate skipped, "
          f"{len(report.errors)} bad row(s) reported")

    # 2. Move the Acme deal forward, audited.
    opp = next(o for o in store.opportunities.values() if o.name == "Acme renewal")
    transition(opp, "negotiation", actor="rep@example.com", audit=service.audit)
    print(f"Transition: {opp.name} is now {opp.stage} "
          f"(audit entries: {len(service.audit.for_aggregate(opp.id))})")

    # 3. AI-assisted next-best action, checked by the validation gate.
    account = store.get_account(opp.account_id)
    draft = draft_next_best_action(opp, account)
    ok, issues = validate_ai_output(draft, opportunity=opp)
    print(f"Next-best action [{draft['priority']}]: {draft['recommended_action']} "
          f"(gate: {'passed' if ok else issues})")

    # 4. Quote through the API service: draft summary must pass the gate.
    status, payload = service.create_quote(opp.id, {"lines": [
        {"description": "Platform licences", "quantity": 50, "unit_price": "1200"},
        {"description": "Onboarding", "quantity": 1, "unit_price": "5000"},
    ]})
    print(f"Quote: HTTP {status}, total ${payload['quote']['total']}, "
          f"status {payload['quote']['status']}")

    # 5. Reconcile CRM vs source.
    findings = reconcile(store, records)
    print(f"Reconciliation: {findings['missing_in_crm']} missing, "
          f"{len(findings['stale_amounts'])} stale, "
          f"{len(findings['orphan_opportunities'])} orphans")
    print(f"Store: {len(store.accounts)} accounts, "
          f"{len(store.opportunities)} opportunities, {len(store.quotes)} quotes")


if __name__ == "__main__":
    main()
