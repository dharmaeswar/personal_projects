"""Metro 2 furnishing validator: reconciliation to the servicing system.

The furnished file is checked against the servicing system of record:
every serviced account must appear in the file, every furnished record
must match its servicing balance, status and date of first delinquency,
and no furnished account may be missing from servicing. Variances are
reported field by field so remediation lands on the source system.
"""

from .parser import amount


def reconcile(furnished_records, servicing_rows):
    """Compare furnished records to servicing-system rows.

    servicing_rows: dicts with keys account_number, balance, status,
    date_of_first_delinquency (MMDDYYYY or ""), product.
    Returns a list of variance dicts.
    """
    furnished_by_acct = {}
    for record in furnished_records:
        acct = record["consumer_account_number"].strip()
        furnished_by_acct[acct] = record
    servicing_by_acct = {row["account_number"]: row
                         for row in servicing_rows}
    variances = []

    for acct, row in servicing_by_acct.items():
        record = furnished_by_acct.get(acct)
        if record is None:
            variances.append({
                "account": acct, "kind": "missing_from_file",
                "field": "record",
                "furnished": "(absent)",
                "servicing": f"balance ${row['balance']:,}, "
                             f"status {row['status']}",
                "detail": "serviced account was not furnished"})
            continue
        if amount(record["current_balance"]) != row["balance"]:
            variances.append({
                "account": acct, "kind": "balance_variance",
                "field": "current_balance",
                "furnished": f"${amount(record['current_balance']):,}",
                "servicing": f"${row['balance']:,}",
                "detail": "furnished balance differs from servicing"})
        if record["account_status"].strip() != row["status"]:
            variances.append({
                "account": acct, "kind": "status_variance",
                "field": "account_status",
                "furnished": record["account_status"].strip(),
                "servicing": row["status"],
                "detail": "furnished status differs from servicing"})
        furnished_dofd = record["date_of_first_delinquency"].strip()
        if furnished_dofd != row["date_of_first_delinquency"]:
            variances.append({
                "account": acct, "kind": "dofd_variance",
                "field": "date_of_first_delinquency",
                "furnished": furnished_dofd or "(blank)",
                "servicing": row["date_of_first_delinquency"] or "(blank)",
                "detail": "furnished DOFD differs from servicing"})

    for acct in furnished_by_acct:
        if acct not in servicing_by_acct:
            variances.append({
                "account": acct, "kind": "not_in_servicing",
                "field": "record",
                "furnished": "present in file",
                "servicing": "(absent)",
                "detail": "furnished account has no servicing record"})
    return variances
