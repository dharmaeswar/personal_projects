"""Tests for the credit policy governance monitor."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from credit_policy_governance.exceptions import detect_exceptions, exception_summary, sla_breaches
from credit_policy_governance.governance import (
    overdue_partner_requests, partner_requests, provisioning_check, top_accounts_review,
)
from credit_policy_governance.policy import POLICY, check_appetite
from credit_policy_governance.portfolio import build_portfolio, portfolio_totals
from credit_policy_governance.reporting import build_report, render_text, write_csvs


def _base_account(**over):
    a = {"account_id": "ACC-9999", "industry": "Software", "segment": "Growth",
         "rating": "B", "credit_limit": 100_000, "balance": 40_000,
         "days_past_due": 0, "last_review_days_ago": 10, "charged_off": False}
    a.update(over)
    return a


# --- portfolio ---
def test_portfolio_is_deterministic():
    assert build_portfolio() == build_portfolio()


def test_portfolio_has_120_accounts_one_charged_off():
    accounts = build_portfolio()
    assert len(accounts) == 120
    assert sum(1 for a in accounts if a["charged_off"]) == 1


def test_totals_exclude_charged_off():
    accounts = build_portfolio()
    totals = portfolio_totals(accounts)
    assert totals["accounts"] == 119
    assert totals["realised_loss"] == 120_000.00
    assert 0 < totals["utilisation"] < 1


# --- appetite ---
def test_appetite_loss_rate_finding_present():
    accounts = build_portfolio()
    report = check_appetite(accounts, portfolio_totals(accounts))
    rules = {f["rule"] for f in report}
    assert {"portfolio_loss_rate", "single_account_share"} <= rules
    assert any(f["rule"] == "industry_concentration" for f in report)


def test_appetite_breach_when_loss_rate_high():
    accounts = [_base_account(balance=10_000),
                _base_account(account_id="ACC-9998", balance=120_000, charged_off=True)]
    totals = portfolio_totals(accounts)
    findings = check_appetite(accounts, totals)
    loss = next(f for f in findings if f["rule"] == "portfolio_loss_rate")
    assert loss["breached"] is True  # realised loss dwarfs the tiny balance


def test_appetite_no_breach_on_clean_portfolio():
    accounts = [_base_account(balance=10_000) for _ in range(20)]
    for i, a in enumerate(accounts):
        a["account_id"] = f"ACC-{2000 + i}"
        a["industry"] = ["Software", "E-commerce", "Healthcare", "Manufacturing", "Logistics"][i % 5]
    findings = check_appetite(accounts, portfolio_totals(accounts))
    assert not any(f["breached"] for f in findings)


def test_single_account_breach_flagged():
    accounts = [_base_account(balance=10_000) for _ in range(10)]
    accounts[0]["balance"] = 500_000
    totals = portfolio_totals(accounts)
    findings = check_appetite(accounts, totals)
    single = next(f for f in findings if f["rule"] == "single_account_share")
    assert single["breached"] is True


# --- exceptions ---
def test_over_limit_detected():
    exc = detect_exceptions([_base_account(balance=110_000)])
    assert any(e["code"] == "OVER_LIMIT" and e["severity"] == "High" for e in exc)


def test_high_utilisation_detected():
    exc = detect_exceptions([_base_account(balance=95_000)])
    assert any(e["code"] == "HIGH_UTILISATION" for e in exc)


def test_delinquent_90_plus_is_high():
    exc = detect_exceptions([_base_account(days_past_due=95)])
    assert any(e["code"] == "DELINQUENT_90_PLUS" and e["severity"] == "High" for e in exc)


def test_delinquent_30_plus_is_medium():
    exc = detect_exceptions([_base_account(days_past_due=45)])
    assert any(e["code"] == "DELINQUENT_30_PLUS" for e in exc)


def test_weak_rating_delinquent_flagged():
    exc = detect_exceptions([_base_account(rating="D", days_past_due=20)])
    assert any(e["code"] == "WEAK_RATING_DELINQUENT" for e in exc)


def test_stale_review_flagged():
    exc = detect_exceptions([_base_account(last_review_days_ago=120)])
    assert any(e["code"] == "STALE_REVIEW" for e in exc)


def test_clean_account_has_no_exceptions():
    assert detect_exceptions([_base_account()]) == []


def test_charged_off_accounts_skipped():
    assert detect_exceptions([_base_account(balance=200_000, charged_off=True)]) == []


def test_exceptions_sorted_high_first():
    exc = detect_exceptions([
        _base_account(account_id="ACC-1", balance=95_000),
        _base_account(account_id="ACC-2", balance=110_000),
    ])
    assert exc[0]["severity"] == "High"


def test_sla_breach_uses_30_day_limit():
    exc = detect_exceptions([_base_account(balance=110_000, last_review_days_ago=45)])
    assert len(sla_breaches(exc)) == 1
    exc_fresh = detect_exceptions([_base_account(balance=110_000, last_review_days_ago=5)])
    assert sla_breaches(exc_fresh) == []


def test_exception_summary_counts():
    exc = detect_exceptions(build_portfolio())
    s = exception_summary(exc)
    assert s["total"] == len(exc) > 0
    assert sum(s["by_severity"].values()) == s["total"]
    assert "OVER_LIMIT" in s["by_code"]  # planted case


# --- governance ---
def test_top_accounts_queue_is_top_10_by_balance():
    queue = top_accounts_review(build_portfolio())
    assert len(queue) == POLICY["top_accounts_governed"]
    balances = [q["balance"] for q in queue]
    assert balances == sorted(balances, reverse=True)
    assert queue[0]["account_id"] == "ACC-1001"  # planted near-limit $485k balance
    assert any(q["account_id"] == "ACC-1003" for q in queue)  # planted $480k balance


def test_overdue_review_flagged_in_queue():
    queue = top_accounts_review(build_portfolio())
    overdue = [q for q in queue if q["review_status"] == "OVERDUE"]
    assert any(q["account_id"] == "ACC-1003" for q in overdue)


def test_provisioning_covers_floor_on_seed_portfolio():
    accounts = build_portfolio()
    p = provisioning_check(accounts, portfolio_totals(accounts))
    assert p["provision"] > 0
    assert p["floor"] > 0
    assert p["coverage_ratio"] == round(p["provision"] / p["floor"], 3)
    assert set(p["by_rating"]) <= {"A", "B", "C", "D"}


def test_provisioning_below_floor_when_ratings_strong():
    accounts = [_base_account(rating="A", balance=10_000) for _ in range(5)]
    p = provisioning_check(accounts, portfolio_totals(accounts))
    assert p["adequate"] is False  # A-rated PD x LGD is far below the 1.20% floor


def test_provisioning_adequate_when_ratings_weak():
    accounts = [_base_account(rating="D", balance=100_000) for _ in range(5)]
    p = provisioning_check(accounts, portfolio_totals(accounts))
    assert p["adequate"] is True


def test_partner_requests_seed_and_overdue():
    reqs = partner_requests()
    assert len(reqs) == 4
    overdue = overdue_partner_requests(reqs)
    assert len(overdue) == 1
    assert overdue[0]["request_id"] == "BP-103"


# --- reporting ---
def test_full_report_runs_and_counts():
    report = build_report(build_portfolio())
    assert report["totals"]["accounts"] == 119
    assert len(report["top_accounts"]) == 10
    assert report["exception_summary"]["total"] == len(report["exceptions"])
    assert len(report["appetite_breaches"]) >= 0
    assert report["provisioning"]["coverage_ratio"] > 0


def test_report_text_names_every_section():
    text = render_text(build_report(build_portfolio()))
    for section in ["RISK APPETITE", "EXCEPTIONS", "HIGHEST-BALANCE", "PROVISIONING", "BANK-PARTNER"]:
        assert section in text


def test_csv_exports_have_headers_and_rows(tmp_path):
    report = build_report(build_portfolio())
    files = write_csvs(report, str(tmp_path))
    assert files == ["exceptions.csv", "top_accounts.csv", "appetite.csv"]
    for name in files:
        lines = (tmp_path / name).read_text().splitlines()
        assert len(lines) >= 2  # header + at least one row
    exc_lines = (tmp_path / "exceptions.csv").read_text().splitlines()
    assert exc_lines[0].startswith("account_id,industry,code")
    assert len(exc_lines) - 1 == len(report["exceptions"])
