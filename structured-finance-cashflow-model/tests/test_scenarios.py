"""Tests for scenarios, sensitivity, and reporting (incl. Excel export)."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from sf_cashflow.pool import PoolParams
from sf_cashflow.scenarios import run_scenario, run_all_scenarios, sensitivity
from sf_cashflow.report import text_summary, write_excel_workbook
from openpyxl import load_workbook


def test_all_scenarios_run():
    results = run_all_scenarios(PoolParams())
    assert set(results) == {"base", "rates_up_200bp", "rates_down_200bp",
                            "fast_prepay_psa300", "slow_prepay_psa50",
                            "default_stress_cdr5", "macro_stress"}
    for name, s in results.items():
        assert s["original_pool"] == 100_000_000.0
        assert s["cumulative_loss"] >= 0


def test_macro_stress_worst_for_subordinate():
    results = run_all_scenarios(PoolParams())
    c_base = results["base"]["tranches"]["C"]["total_cash"]
    c_macro = results["macro_stress"]["tranches"]["C"]["total_cash"]
    assert c_macro < c_base
    assert (results["macro_stress"]["cumulative_loss"]
            > results["base"]["cumulative_loss"])
    assert results["macro_stress"]["first_trigger_breach_month"] is not None


def test_fast_prepay_shortens_senior_wal():
    _, base = run_scenario("base", PoolParams())
    _, fast = run_scenario("fast_prepay_psa300", PoolParams())
    assert (fast["tranches"]["A"]["wal_years"]
            < base["tranches"]["A"]["wal_years"])


def test_sensitivity_monotone_in_cdr():
    sens = sensitivity(PoolParams())
    assert sens["cdr_+100bp"]["cumulative_loss"] > sens["base"]["cumulative_loss"]
    assert sens["cdr_+300bp"]["cumulative_loss"] > sens["cdr_+100bp"]["cumulative_loss"]
    assert sens["cdr_+300bp"]["tranche_C_cash"] < sens["base"]["tranche_C_cash"]
    assert (sens["recovery_60pct"]["cumulative_loss"]
            < sens["recovery_25pct"]["cumulative_loss"])


def test_text_summary_names_tranches():
    _, summary = run_scenario("base", PoolParams())
    text = text_summary(summary)
    assert "Tranche A" in text and "Tranche B" in text and "Tranche C" in text


def test_excel_workbook_has_three_sheets(tmp_path):
    schedule, base = run_scenario("base", PoolParams())
    summaries = run_all_scenarios(PoolParams())
    path = str(tmp_path / "cashflows.xlsx")
    write_excel_workbook(schedule, summaries, path)
    wb = load_workbook(path)
    assert wb.sheetnames == ["Cashflows", "Scenarios", "Triggers"]
    ws = wb["Cashflows"]
    assert ws.max_row == len(schedule) + 1
    assert ws.cell(row=1, column=1).value == "Month"
    ws2 = wb["Scenarios"]
    assert ws2.max_row == len(summaries) + 1
    assert ws2.cell(row=2, column=1).value == "base"
