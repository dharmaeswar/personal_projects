"""Private-credit (PFS-style) BI layer (added Dec 10, 2026).

Extends this project for a Business Intelligence Developer / Business
Analyst role supporting public & private loan, CLO and long/short credit
desks: a synthetic loan-level portfolio, the MS-SQL (T-SQL) queries a BI
developer would ship against it, the same metrics computed in Python so
the two can be reconciled, and Power BI / Tableau dashboard specs that
consume the checked measures. All data is synthetic and seeded; nothing
here is real fund, borrower or BlackRock/HPS data, and nothing drives a
real SQL Server, Power BI or Tableau service.
"""

import random
import sqlite3
from collections import defaultdict

SECTORS = ["Healthcare", "Software", "Industrials", "Consumer", "Energy"]
STRATEGIES = ["Senior Direct Lending", "Junior Capital", "CLO", "Liquid Credit"]
RATINGS = ["BB", "B+", "B", "B-", "CCC+"]


def build_portfolio(seed=42, n=120):
    """Seeded synthetic private-credit loan book (amounts in USD millions)."""
    rng = random.Random(seed)
    loans = []
    for i in range(n):
        commitment = round(rng.uniform(5, 80), 2)
        funded_pct = rng.uniform(0.55, 1.0)
        loans.append({
            "loan_id": f"PC-{i + 1:04d}",
            "borrower": f"Borrower {rng.randint(1, 60):02d}",
            "sector": rng.choice(SECTORS),
            "strategy": rng.choice(STRATEGIES),
            "rating": rng.choice(RATINGS),
            "vintage": rng.randint(2021, 2026),
            "maturity_year": rng.randint(2027, 2032),
            "commitment_musd": commitment,
            "funded_musd": round(commitment * funded_pct, 2),
            "spread_bps": rng.randint(325, 750),
            "nav_musd": 0.0,  # filled below, after funded is known
        })
    for loan in loans:
        loan["nav_musd"] = round(loan["funded_musd"] * rng.uniform(0.94, 1.02), 2)
    # Planted defects the BI layer must quarantine, never publish.
    loans.append(dict(loans[0]))  # duplicate loan_id
    bad = dict(loans[1], loan_id="PC-BAD1", funded_musd=-4.0)
    loans.append(bad)
    over = dict(loans[2], loan_id="PC-BAD2",
                funded_musd=round(loans[2]["commitment_musd"] + 10, 2))
    loans.append(over)
    return loans


def clean_portfolio(loans):
    """Split into publishable loans and quarantined defects with reasons."""
    seen, clean, quarantined = set(), [], []
    for loan in loans:
        if loan["loan_id"] in seen:
            quarantined.append((loan["loan_id"], "duplicate loan_id"))
        elif loan["funded_musd"] < 0 or loan["commitment_musd"] <= 0:
            quarantined.append((loan["loan_id"], "negative funded/commitment"))
        elif loan["funded_musd"] > loan["commitment_musd"] + 1e-9:
            quarantined.append((loan["loan_id"], "funded exceeds commitment"))
        else:
            seen.add(loan["loan_id"])
            clean.append(loan)
    return clean, quarantined


def portfolio_metrics(clean):
    """Desk metrics: exposure, unfunded, WA spread, maturity wall, concentration."""
    total_funded = sum(l["funded_musd"] for l in clean)
    total_commit = sum(l["commitment_musd"] for l in clean)
    by = lambda key: {k: round(sum(l["funded_musd"] for l in clean if l[key] == k), 2)
                      for k in sorted({l[key] for l in clean})}
    borrower = defaultdict(float)
    for l in clean:
        borrower[l["borrower"]] += l["funded_musd"]
    shares = [v / total_funded for v in borrower.values()]
    return {
        "loan_count": len(clean),
        "total_commitment_musd": round(total_commit, 2),
        "total_funded_musd": round(total_funded, 2),
        "unfunded_musd": round(total_commit - total_funded, 2),
        "total_nav_musd": round(sum(l["nav_musd"] for l in clean), 2),
        "wa_spread_bps": round(
            sum(l["funded_musd"] * l["spread_bps"] for l in clean) / total_funded, 1),
        "funded_by_sector": by("sector"),
        "funded_by_strategy": by("strategy"),
        "funded_by_rating": by("rating"),
        "maturity_wall": {str(y): round(sum(
            l["funded_musd"] for l in clean if l["maturity_year"] == y), 2)
            for y in sorted({l["maturity_year"] for l in clean})},
        "top_borrower": max(borrower, key=borrower.get),
        "top_borrower_share_pct": round(100 * max(shares), 2),
        "borrower_hhi": round(sum(s * s for s in shares), 4),
    }


# The MS-SQL a BI developer ships for these desks (T-SQL dialect). Kept as
# text for review/BRD traceability; reconciliation below runs the portable
# equivalent in SQLite against the same seeded rows.
MSSQL_QUERIES = {
    "exposure_by_sector_strategy": """
        SELECT sector, strategy,
               COUNT(*) AS loan_count,
               SUM(funded_musd) AS funded_musd,
               SUM(commitment_musd - funded_musd) AS unfunded_musd,
               SUM(funded_musd * spread_bps) / NULLIF(SUM(funded_musd), 0)
                   AS wa_spread_bps
        FROM dbo.fact_private_credit_loan
        WHERE is_quarantined = 0
        GROUP BY sector, strategy
        ORDER BY funded_musd DESC;""",
    "maturity_wall": """
        SELECT maturity_year, SUM(funded_musd) AS funded_musd,
               SUM(SUM(funded_musd)) OVER (ORDER BY maturity_year)
                   AS cumulative_musd
        FROM dbo.fact_private_credit_loan
        WHERE is_quarantined = 0
        GROUP BY maturity_year;""",
    "top_borrowers": """
        SELECT TOP (10) borrower, SUM(funded_musd) AS funded_musd,
               100.0 * SUM(funded_musd) / SUM(SUM(funded_musd)) OVER ()
                   AS share_pct
        FROM dbo.fact_private_credit_loan
        WHERE is_quarantined = 0
        GROUP BY borrower
        ORDER BY funded_musd DESC;""",
    "stale_nav_check": """
        SELECT loan_id, borrower, nav_musd, funded_musd
        FROM dbo.fact_private_credit_loan
        WHERE is_quarantined = 0
          AND (nav_musd IS NULL OR nav_musd <= 0
               OR ABS(nav_musd / NULLIF(funded_musd, 0) - 1) > 0.10);""",
}


def reconcile_sql(clean, metrics):
    """Run portable SQL over the clean rows; fail if it disagrees with Python."""
    con = sqlite3.connect(":memory:")
    con.execute("CREATE TABLE loans (sector TEXT, strategy TEXT, "
                "commitment_musd REAL, funded_musd REAL, spread_bps INTEGER)")
    con.executemany("INSERT INTO loans VALUES (?,?,?,?,?)",
                    [(l["sector"], l["strategy"], l["commitment_musd"],
                      l["funded_musd"], l["spread_bps"]) for l in clean])
    sql_funded, sql_unfunded, sql_wa = con.execute(
        "SELECT SUM(funded_musd), SUM(commitment_musd - funded_musd), "
        "SUM(funded_musd * spread_bps) / SUM(funded_musd) FROM loans").fetchone()
    con.close()
    checks = {
        "funded": abs(sql_funded - metrics["total_funded_musd"]) < 0.01,
        "unfunded": abs(sql_unfunded - metrics["unfunded_musd"]) < 0.01,
        "wa_spread": abs(sql_wa - metrics["wa_spread_bps"]) < 0.1,
    }
    return {"sql_funded_musd": round(sql_funded, 2), "checks": checks,
            "all_match": all(checks.values())}


def dashboard_specs(metrics):
    """Power BI and Tableau page specs over the same governed measures."""
    measures = ["Total Funded", "Unfunded Commitments", "Total NAV",
                "WA Spread (bps)", "Top Borrower Share %"]
    return {
        "power_bi": {"pages": [
            {"page": "Portfolio Overview", "visuals": ["KPI cards: " + ", ".join(measures),
             "funded by sector (bar)", "funded by strategy (donut)"]},
            {"page": "Risk & Maturity", "visuals": ["maturity wall (column)",
             "funded by rating (bar)", "top borrowers (table)"]}],
            "refresh": "scheduled, quarantined rows excluded, DQ score card"},
        "tableau": {"worksheets": ["Sector Exposure", "Maturity Wall",
                                   "Borrower Concentration"],
                    "filters": ["strategy", "sector", "vintage", "rating"],
                    "extract_refresh": "daily, after SQL reconciliation passes"},
        "measure_count": len(measures),
        "headline_funded_musd": metrics["total_funded_musd"],
    }
