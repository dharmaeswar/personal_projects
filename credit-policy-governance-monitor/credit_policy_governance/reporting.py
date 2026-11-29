"""Portfolio reporting: the governance report and Hex-ready CSV exports.

The report is the monthly governance pack: appetite findings, exception
register summary, highest-balance review queue, provisioning check and
partner requests. The CSVs are the same figures in a form a Hex
dashboard (or Excel) can read directly — one row per exception, account
and appetite rule.
"""
import csv
import os

from .exceptions import detect_exceptions, exception_summary, sla_breaches
from .governance import (overdue_partner_requests, partner_requests,
                         provisioning_check, top_accounts_review)
from .policy import check_appetite, POLICY
from .portfolio import portfolio_totals


def build_report(accounts, policy=None):
    """Run every governance check and return the full report dict."""
    policy = policy or POLICY
    totals = portfolio_totals(accounts)
    appetite = check_appetite(accounts, totals, policy)
    exceptions = detect_exceptions(accounts, policy)
    queue = top_accounts_review(accounts, policy)
    for item in queue:
        item["share_of_portfolio"] = round(item["balance"] / totals["total_balance"], 4)
    provision = provisioning_check(accounts, totals, policy)
    requests = partner_requests()
    return {
        "policy_version": policy["version"],
        "totals": totals,
        "appetite": appetite,
        "appetite_breaches": [f for f in appetite if f["breached"]],
        "exceptions": exceptions,
        "exception_summary": exception_summary(exceptions),
        "sla_breaches": sla_breaches(exceptions, policy),
        "top_accounts": queue,
        "overdue_reviews": [q for q in queue if q["review_status"] == "OVERDUE"],
        "provisioning": provision,
        "partner_requests": requests,
        "overdue_partner_requests": overdue_partner_requests(requests),
    }


def render_text(report):
    """Render the governance pack as plain text."""
    lines = []
    lines.append(f"CREDIT POLICY GOVERNANCE PACK — policy v{report['policy_version']}")
    t = report["totals"]
    lines.append(f"Portfolio: {t['accounts']} live accounts, balances ${t['total_balance']:,.0f}, "
                 f"utilisation {t['utilisation']:.1%}, realised losses ${t['realised_loss']:,.0f}")
    lines.append("")
    lines.append("RISK APPETITE STATEMENT")
    for f in report["appetite"]:
        flag = "BREACH" if f["breached"] else "ok"
        lines.append(f"  [{flag}] {f['rule']}: {f['observed']:.2%} vs limit {f['limit']:.2%} — {f['detail']}")
    lines.append("")
    s = report["exception_summary"]
    lines.append(f"EXCEPTIONS: {s['total']} open ({s['by_severity']}); "
                 f"{len(report['sla_breaches'])} past the 30-day clearance SLA")
    for code, count in sorted(s["by_code"].items()):
        lines.append(f"  {code}: {count}")
    lines.append("")
    lines.append(f"HIGHEST-BALANCE ACCOUNTS (top {len(report['top_accounts'])} governed): "
                 f"{len(report['overdue_reviews'])} reviews OVERDUE")
    for q in report["top_accounts"]:
        lines.append(f"  #{q['rank']} {q['account_id']} {q['industry']} {q['rating']} "
                     f"${q['balance']:,.0f} ({q['share_of_portfolio']:.1%}) — {q['review_status']}, "
                     f"last review {q['last_review_days_ago']}d ago")
    lines.append("")
    p = report["provisioning"]
    lines.append(f"PROVISIONING: ${p['provision']:,.0f} vs floor ${p['floor']:,.0f} "
                 f"(coverage {p['coverage_ratio']:.2f}x — {'ADEQUATE' if p['adequate'] else 'BELOW FLOOR'})")
    lines.append("")
    lines.append(f"BANK-PARTNER REQUESTS: {len(report['partner_requests'])} logged, "
                 f"{len(report['overdue_partner_requests'])} OVERDUE")
    for r in report["partner_requests"]:
        lines.append(f"  {r['request_id']} {r['partner']} — {r['topic']} [{r['status']}, due in {r['due_in_days']}d]")
    return "\n".join(lines) + "\n"


def write_csvs(report, out_dir):
    """Write Hex-dashboard-ready CSVs next to the report."""
    os.makedirs(out_dir, exist_ok=True)
    with open(os.path.join(out_dir, "exceptions.csv"), "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["account_id", "industry", "code", "severity", "balance", "age_days", "status"])
        for e in report["exceptions"]:
            w.writerow([e["account_id"], e["industry"], e["code"], e["severity"],
                        f"{e['balance']:.2f}", e["age_days"], e["status"]])
    with open(os.path.join(out_dir, "top_accounts.csv"), "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["rank", "account_id", "industry", "rating", "balance",
                    "share_of_portfolio", "last_review_days_ago", "review_status"])
        for q in report["top_accounts"]:
            w.writerow([q["rank"], q["account_id"], q["industry"], q["rating"],
                        f"{q['balance']:.2f}", q["share_of_portfolio"],
                        q["last_review_days_ago"], q["review_status"]])
    with open(os.path.join(out_dir, "appetite.csv"), "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["rule", "observed", "limit", "breached", "detail"])
        for f in report["appetite"]:
            w.writerow([f["rule"], f["observed"], f["limit"], f["breached"], f["detail"]])
    return ["exceptions.csv", "top_accounts.csv", "appetite.csv"]
