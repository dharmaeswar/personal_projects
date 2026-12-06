"""BI measures and star-schema export for the reporting suite.

Adds the piece a Business Intelligence Developer owns in a BI tool:
a star schema (one fact table, dimension tables) plus a measures
catalogue. The measures are written down with DAX-style definitions
(the formula a BI model would carry), computed here in Python from
the validated rows, and cross-checked against independent SQL
aggregates — so a wrong measure fails the run instead of reaching
a dashboard. No BI tool is claimed: this module produces the
model-ready CSVs and the measure definitions, it does not open
or drive Power BI or any other BI product.
"""

import csv
import os

MEASURE_FIELDS = ["month", "txn_count", "volume", "avg_ticket",
                  "active_accounts", "volume_change_pct",
                  "running_total", "share_of_total_pct"]
CHANNEL_MEASURE_FIELDS = ["channel", "txn_count", "volume",
                          "avg_ticket", "share_of_total_pct"]


def safe_divide(numerator, denominator):
    """DAX DIVIDE behaviour: None instead of an error on zero/None."""
    if numerator is None or denominator is None or denominator == 0:
        return None
    return numerator / denominator


def compute_measures(monthly, channels):
    """Monthly and channel measures from the KPI aggregates.

    monthly: rows from analysis.month_over_month(kpi_by_month(valid)).
    channels: rows from analysis.kpi_by_channel(valid).
    Returns {"total_volume", "total_txns", "monthly", "channels",
    "catalogue"}; monthly rows gain running_total and
    share_of_total_pct, channel rows gain share_of_total_pct.
    """
    total_volume = round(sum(r["volume"] for r in monthly), 2)
    total_txns = sum(r["txn_count"] for r in monthly)
    running = 0.0
    monthly_measures = []
    for row in monthly:
        running = round(running + row["volume"], 2)
        share = safe_divide(row["volume"] * 100, total_volume)
        monthly_measures.append(dict(row, running_total=running,
                                     share_of_total_pct=(None if share is None
                                                         else round(share, 2))))
    channel_measures = []
    for row in channels:
        share = safe_divide(row["volume"] * 100, total_volume)
        channel_measures.append(dict(row, share_of_total_pct=(
            None if share is None else round(share, 2))))
    catalogue = [
        {"measure": "Total Volume",
         "definition": "SUM of valid transaction amounts",
         "dax_style": "Total Volume = SUM(fact_transactions[amount])"},
        {"measure": "MoM % Change",
         "definition": "Volume change vs the prior month, as a percent",
         "dax_style": "MoM % Change = DIVIDE([Total Volume] - "
                      "[Prior Month Volume], [Prior Month Volume])"},
        {"measure": "Running Total",
         "definition": "Cumulative volume from the first month to this month",
         "dax_style": "Running Total = CALCULATE([Total Volume], "
                      "FILTER(ALL(dim_month), dim_month[month] <= "
                      "MAX(dim_month[month])))"},
        {"measure": "Channel Share %",
         "definition": "Channel volume as a percent of total volume",
         "dax_style": "Channel Share % = DIVIDE([Total Volume], "
                      "CALCULATE([Total Volume], ALL(dim_channel)))"},
        {"measure": "Avg Ticket",
         "definition": "Average valid transaction amount",
         "dax_style": "Avg Ticket = DIVIDE([Total Volume], "
                      "COUNTROWS(fact_transactions))"},
    ]
    return {"total_volume": total_volume, "total_txns": total_txns,
            "monthly": monthly_measures, "channels": channel_measures,
            "catalogue": catalogue}


def export_star_schema(conn, valid, out_dir):
    """Write fact + dimension CSVs and measures.csv into out_dir.

    Fact rows come from validated transactions only, so exceptions
    never reach the model. Returns the sorted list of files written.
    """
    os.makedirs(out_dir, exist_ok=True)
    written = []

    def _write(name, rows, fields):
        path = os.path.join(out_dir, name)
        with open(path, "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=fields)
            w.writeheader()
            for row in rows:
                w.writerow({k: row.get(k, "") for k in fields})
        written.append(name)

    account_client = {r["account_id"]: r["client_id"] for r in conn.execute(
        "SELECT account_id, client_id FROM accounts")}
    _write("fact_transactions.csv",
           [{"txn_id": d["txn_id"], "client_id": account_client[d["account_id"]],
             "account_id": d["account_id"], "month": d["month"],
             "channel": d["channel"], "txn_type": d["txn_type"],
             "amount": d["amount"]} for d in valid],
           ["txn_id", "client_id", "account_id", "month", "channel",
            "txn_type", "amount"])
    _write("dim_client.csv",
           [dict(r) for r in conn.execute(
               "SELECT client_id, segment, region, join_month FROM clients"
               " ORDER BY client_id")],
           ["client_id", "segment", "region", "join_month"])
    _write("dim_account.csv",
           [dict(r) for r in conn.execute(
               "SELECT account_id, client_id, account_type, open_month"
               " FROM accounts ORDER BY account_id")],
           ["account_id", "client_id", "account_type", "open_month"])
    channels = sorted({d["channel"] for d in valid})
    _write("dim_channel.csv",
           [{"channel": c} for c in channels], ["channel"])
    months = sorted({d["month"] for d in valid})
    _write("dim_month.csv",
           [{"month": m} for m in months], ["month"])
    return sorted(written)


def write_measures_csv(measures, out_dir):
    """Write the monthly and channel measure tables as CSVs."""
    os.makedirs(out_dir, exist_ok=True)
    written = []
    for name, rows, fields in [
            ("measures_by_month.csv", measures["monthly"], MEASURE_FIELDS),
            ("measures_by_channel.csv", measures["channels"],
             CHANNEL_MEASURE_FIELDS)]:
        path = os.path.join(out_dir, name)
        with open(path, "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=fields)
            w.writeheader()
            for row in rows:
                w.writerow({k: row.get(k, "") for k in fields})
        written.append(name)
    path = os.path.join(out_dir, "measures_catalogue.csv")
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["measure", "definition", "dax_style"])
        w.writeheader()
        for row in measures["catalogue"]:
            w.writerow(row)
    written.append("measures_catalogue.csv")
    return sorted(written)


def validate_measures_against_sql(conn, measures):
    """Cross-check the Python measures against SQL aggregates.

    Returns a list of mismatches (empty when Python and SQL agree
    within 0.01). Uses the same valid-row filter as
    validate.reconcile_python_vs_sql: non-null, non-negative amounts,
    first row per txn_id, accounts belonging to a known client.
    """
    valid_filter = (
        "WHERE amount IS NOT NULL AND amount >= 0"
        " AND t.row_id = (SELECT MIN(row_id) FROM transactions t2"
        "                WHERE t2.txn_id = t.txn_id)"
        " AND t.account_id IN (SELECT a.account_id FROM accounts a"
        "                      JOIN clients c ON c.client_id = a.client_id)")
    mismatches = []
    sql_total = conn.execute(
        "SELECT SUM(amount) AS total FROM transactions t " + valid_filter
    ).fetchone()["total"]
    if sql_total is None or abs(sql_total - measures["total_volume"]) > 0.01:
        mismatches.append({"check": "total_volume",
                           "python_total": measures["total_volume"],
                           "sql_total": None if sql_total is None
                           else round(sql_total, 2)})
    sql_monthly = {r["month"]: r["total"] for r in conn.execute(
        "SELECT month, SUM(amount) AS total FROM transactions t "
        + valid_filter + " GROUP BY month")}
    for row in measures["monthly"]:
        sql_value = sql_monthly.get(row["month"])
        if sql_value is None or abs(sql_value - row["volume"]) > 0.01:
            mismatches.append({"check": "monthly_volume", "month": row["month"],
                               "python_total": row["volume"],
                               "sql_total": None if sql_value is None
                               else round(sql_value, 2)})
    return mismatches
