"""Reporting: plain-text and JSON summaries plus an Excel cash-flow workbook.

The Excel workbook is the spreadsheet-based view of the model: a monthly
cash-flow schedule sheet, a scenario summary sheet, and a trigger-test sheet
-- the same shape a modelling team hands to a reviewer for sign-off.
"""

import json

from openpyxl import Workbook
from openpyxl.styles import Font


def text_summary(summary):
    lines = [f"Scenario: {summary.get('scenario', 'base')}"]
    lines.append(f"Original pool: ${summary['original_pool']:,.0f}")
    lines.append(f"Months run: {summary['months_run']}")
    lines.append(f"Cumulative loss: ${summary['cumulative_loss']:,.0f}")
    breach = summary["first_trigger_breach_month"]
    lines.append("First trigger breach month: "
                 + (str(breach) if breach else "none"))
    for name, t in summary["tranches"].items():
        lines.append(
            f"Tranche {name}: cash ${t['total_cash']:,.0f} "
            f"(interest ${t['interest_paid']:,.0f}, "
            f"principal ${t['principal_paid']:,.0f}), "
            f"ending balance ${t['ending_balance']:,.0f}, "
            f"WAL {t.get('wal_years', 0.0)} yrs")
    lines.append(f"Total residual to equity: ${summary['total_residual']:,.0f}")
    lines.append(f"Total fees: ${summary['total_fees']:,.0f}")
    return "\n".join(lines)


def write_json_summary(summary, path):
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(summary, fh, indent=2)


def write_excel_workbook(schedule, scenario_summaries, path):
    """Write the cash-flow schedule, scenario summary and trigger sheets."""
    wb = Workbook()
    ws = wb.active
    ws.title = "Cashflows"
    headers = ["Month", "Pool balance", "Collections", "Fee",
               "Interest A", "Interest B", "Interest C",
               "Principal A", "Principal B", "Principal C",
               "Reserve", "Residual", "OC ratio", "IC ratio",
               "Loss ratio", "Tests pass"]
    ws.append(headers)
    for cell in ws[1]:
        cell.font = Font(bold=True)
    for s in schedule:
        ws.append([
            s["month"], round(s["pool_balance"], 2),
            round(s["collections"], 2), round(s["fee"], 2),
            round(s["interest"].get("A", 0.0), 2),
            round(s["interest"].get("B", 0.0), 2),
            round(s["interest"].get("C", 0.0), 2),
            round(s["principal"].get("A", 0.0), 2),
            round(s["principal"].get("B", 0.0), 2),
            round(s["principal"].get("C", 0.0), 2),
            round(s["reserve"], 2), round(s["residual"], 2),
            round(s["oc_ratio"], 4) if s["oc_ratio"] != float("inf") else None,
            round(s["ic_ratio"], 4) if s["ic_ratio"] != float("inf") else None,
            round(s["loss_ratio"], 4),
            "PASS" if s["tests_pass"] else "FAIL",
        ])

    ws2 = wb.create_sheet("Scenarios")
    ws2.append(["Scenario", "Cumulative loss", "First breach month",
                "Cash A", "Cash B", "Cash C", "Residual", "WAL A", "WAL B",
                "WAL C"])
    for cell in ws2[1]:
        cell.font = Font(bold=True)
    for name, s in scenario_summaries.items():
        ws2.append([
            name, round(s["cumulative_loss"], 2),
            s["first_trigger_breach_month"] or "none",
            round(s["tranches"]["A"]["total_cash"], 2),
            round(s["tranches"]["B"]["total_cash"], 2),
            round(s["tranches"]["C"]["total_cash"], 2),
            round(s["total_residual"], 2),
            s["tranches"]["A"].get("wal_years", 0.0),
            s["tranches"]["B"].get("wal_years", 0.0),
            s["tranches"]["C"].get("wal_years", 0.0),
        ])

    ws3 = wb.create_sheet("Triggers")
    ws3.append(["Month", "OC ratio", "IC ratio", "Loss ratio", "Tests pass"])
    for cell in ws3[1]:
        cell.font = Font(bold=True)
    for s in schedule:
        ws3.append([
            s["month"],
            round(s["oc_ratio"], 4) if s["oc_ratio"] != float("inf") else None,
            round(s["ic_ratio"], 4) if s["ic_ratio"] != float("inf") else None,
            round(s["loss_ratio"], 4),
            "PASS" if s["tests_pass"] else "FAIL",
        ])
    wb.save(path)
