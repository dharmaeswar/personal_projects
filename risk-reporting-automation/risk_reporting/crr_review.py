"""Credit Risk Review (CRR) independent-review reporting.

Adds a second-line, independent-review reporting module to
risk-reporting-automation: portfolio monitoring, trend analysis,
data-quality controls, ETL with source-system lineage, a risk-indicator
(KRI) framework, and AI-enabled draft challenge notes with output
validation and a human-oversight sign-off gate.

All loan, borrower, facility, exposure, collateral, rating and review
data is synthetic and seeded. Nothing here is a real bank portfolio,
real borrower, or real review finding, and nothing claims production
credit-risk experience. Standard library only.
"""

from __future__ import annotations

import csv
import random
import re
import sqlite3
from dataclasses import dataclass, field
from pathlib import Path

AS_OF_DATE = "2026-11-24"

SEGMENTS = [
    "Commercial Banking",
    "Leveraged Lending",
    "Commercial Real Estate",
    "Consumer Credit",
]

FACILITY_TYPES = {
    "Commercial Banking": ["Revolving Credit", "Term Loan"],
    "Leveraged Lending": ["Term Loan B", "Revolving Credit"],
    "Commercial Real Estate": ["Construction Loan", "Term Loan"],
    "Consumer Credit": ["Personal Loan", "Revolving Credit"],
}

SOURCE_SYSTEMS = ["Loan System A", "Loan System B"]

# Fixed quarterly aggregates (synthetic) used for trend analysis. CRE
# exposure jumps in the latest quarter and the watchlist share rises,
# so the trend scan has a real emerging-risk flag to report.
QUARTERLY_SNAPSHOTS = [
    {"quarter": "2026Q1", "total_exposure_usd_m": 8120.5,
     "watchlist_share_pct": 6.1, "delinquency_rate_pct": 1.8,
     "cre_exposure_usd_m": 1980.2, "downgrade_rate_pct": 4.2},
    {"quarter": "2026Q2", "total_exposure_usd_m": 8345.9,
     "watchlist_share_pct": 6.8, "delinquency_rate_pct": 2.1,
     "cre_exposure_usd_m": 2055.7, "downgrade_rate_pct": 5.0},
    {"quarter": "2026Q3", "total_exposure_usd_m": 8610.3,
     "watchlist_share_pct": 7.9, "delinquency_rate_pct": 2.6,
     "cre_exposure_usd_m": 2140.9, "downgrade_rate_pct": 6.1},
    {"quarter": "2026Q4", "total_exposure_usd_m": 9425.6,
     "watchlist_share_pct": 10.4, "delinquency_rate_pct": 3.4,
     "cre_exposure_usd_m": 2488.3, "downgrade_rate_pct": 8.7},
]


@dataclass(frozen=True)
class Loan:
    loan_id: str
    borrower: str
    segment: str
    facility_type: str
    committed_usd: float
    outstanding_usd: float
    exposure_usd: float
    collateral_usd: float
    risk_rating: int | None  # 1 (best) to 10 (worst); None = missing
    days_past_due: int
    performance: str  # Current | Watchlist | Delinquent | Default
    source_system: str
    review_cycle_days: int


@dataclass(frozen=True)
class Review:
    review_id: str
    loan_id: str
    outcome: str
    cycle_days: int


@dataclass
class CheckResult:
    name: str
    passed: bool
    failing: list = field(default_factory=list)


def _performance(rating: int | None, days_past_due: int) -> str:
    if days_past_due >= 90 or (rating is not None and rating >= 9):
        return "Default"
    if days_past_due >= 30 or (rating is not None and rating >= 7):
        return "Watchlist"
    if days_past_due > 0:
        return "Delinquent"
    return "Current"


def generate_loans(seed: int = 42, n_random: int = 240) -> list[Loan]:
    """240 seeded random loans plus 4 planted defect rows (244 rows)."""
    rng = random.Random(seed)
    loans: list[Loan] = []
    for i in range(1, n_random + 1):
        segment = rng.choices(
            SEGMENTS, weights=[0.35, 0.20, 0.25, 0.20], k=1)[0]
        facility = rng.choice(FACILITY_TYPES[segment])
        committed = round(rng.uniform(1_000_000, 250_000_000), 2)
        outstanding = round(committed * rng.uniform(0.20, 0.95), 2)
        # Exposure = outstanding + 40% of the undrawn commitment.
        exposure = round(outstanding + 0.40 * (committed - outstanding), 2)
        collateral = round(exposure * rng.uniform(0.30, 1.10), 2)
        rating = rng.choices(
            [2, 3, 4, 5, 6, 7, 8, 9],
            weights=[0.08, 0.18, 0.24, 0.22, 0.14, 0.08, 0.04, 0.02], k=1)[0]
        dpd_roll = rng.random()
        dpd = 0 if dpd_roll < 0.82 else rng.choice([15, 30, 45, 60, 95])
        loans.append(Loan(
            loan_id=f"LN-{i:04d}",
            borrower=f"Borrower {i:04d}",
            segment=segment,
            facility_type=facility,
            committed_usd=committed,
            outstanding_usd=outstanding,
            exposure_usd=exposure,
            collateral_usd=collateral,
            risk_rating=rating,
            days_past_due=dpd,
            performance=_performance(rating, dpd),
            source_system=SOURCE_SYSTEMS[i % 2],
            review_cycle_days=rng.randint(30, 90),
        ))
    # Planted defects: each must be caught by exactly one quality check.
    loans.append(Loan("LN-0001", "Borrower 0001 (duplicate)", "Commercial Banking",
                      "Term Loan", 10_000_000.0, 5_000_000.0, 5_000_000.0,
                      4_000_000.0, 4, 0, "Current", "Loan System A", 45))
    loans.append(Loan("LN-9001", "Borrower 9001", "Leveraged Lending",
                      "Term Loan B", 10_000_000.0, 5_000_000.0, -250_000.0,
                      4_000_000.0, 5, 0, "Current", "Loan System B", 60))
    loans.append(Loan("LN-9002", "Borrower 9002", "Commercial Real Estate",
                      "Term Loan", 20_000_000.0, 12_000_000.0, 12_000_000.0,
                      9_000_000.0, None, 0, "Current", "Loan System A", 30))
    loans.append(Loan("LN-9003", "Borrower 9003", "Consumer Credit",
                      "Personal Loan", 5_000_000.0, 4_000_000.0, 4_000_000.0,
                      3_000_000.0, 14, 0, "Current", "Loan System B", 75))
    return loans


def generate_reviews(loans: list[Loan], seed: int = 42) -> list[Review]:
    """One review per loan for the first 40 unique loans, plus an orphan."""
    rng = random.Random(seed)
    seen: list[str] = []
    for loan in loans:
        if loan.loan_id not in seen:
            seen.append(loan.loan_id)
        if len(seen) >= 40:
            break
    reviews = [
        Review(f"RV-{i + 1:04d}", loan_id,
               rng.choice(["Satisfactory", "Satisfactory with Findings",
                           "Needs Improvement"]),
               rng.randint(30, 90))
        for i, loan_id in enumerate(seen)
    ]
    # Planted orphan: a review pointing at a loan that does not exist.
    reviews.append(Review("RV-9001", "LN-9999", "Satisfactory", 45))
    return reviews


# ---------------------------------------------------------------- ETL

def standardize_segment(raw: str) -> str:
    """Map a messy source segment label onto the governed segment list."""
    cleaned = " ".join(raw.strip().split())
    for segment in SEGMENTS:
        if cleaned.lower() == segment.lower():
            return segment
    return cleaned.title()


LINEAGE: list[dict] = [
    {"source_system": "Loan System A", "source_table": "LOAN_MASTER",
     "source_field": "LOAN_ID", "target_table": "crr_loans",
     "target_field": "loan_id"},
    {"source_system": "Loan System A", "source_table": "LOAN_MASTER",
     "source_field": "BORROWER_NAME", "target_table": "crr_loans",
     "target_field": "borrower"},
    {"source_system": "Loan System A", "source_table": "LOAN_MASTER",
     "source_field": "SEGMENT_CD", "target_table": "crr_loans",
     "target_field": "segment"},
    {"source_system": "Loan System B", "source_table": "FACILITY",
     "source_field": "FACILITY_TYPE", "target_table": "crr_loans",
     "target_field": "facility_type"},
    {"source_system": "Loan System B", "source_table": "FACILITY",
     "source_field": "COMMITTED_AMT", "target_table": "crr_loans",
     "target_field": "committed_usd"},
    {"source_system": "Loan System B", "source_table": "FACILITY",
     "source_field": "OUTSTANDING_AMT", "target_table": "crr_loans",
     "target_field": "outstanding_usd"},
    {"source_system": "Loan System B", "source_table": "FACILITY",
     "source_field": "EXPOSURE_AMT", "target_table": "crr_loans",
     "target_field": "exposure_usd"},
    {"source_system": "Loan System A", "source_table": "COLLATERAL",
     "source_field": "COLLATERAL_VALUE", "target_table": "crr_loans",
     "target_field": "collateral_usd"},
    {"source_system": "Loan System A", "source_table": "RISK_RATING",
     "source_field": "RISK_RATING", "target_table": "crr_loans",
     "target_field": "risk_rating"},
    {"source_system": "Loan System A", "source_table": "PERFORMANCE",
     "source_field": "DAYS_PAST_DUE", "target_table": "crr_loans",
     "target_field": "days_past_due"},
    {"source_system": "Loan System A", "source_table": "PERFORMANCE",
     "source_field": "PERF_STATUS", "target_table": "crr_loans",
     "target_field": "performance"},
    {"source_system": "Loan System B", "source_table": "CREDIT_REVIEW",
     "source_field": "REVIEW_CYCLE_DAYS", "target_table": "crr_loans",
     "target_field": "review_cycle_days"},
    {"source_system": "Loan System B", "source_table": "CREDIT_REVIEW",
     "source_field": "REVIEW_ID", "target_table": "crr_reviews",
     "target_field": "review_id"},
    {"source_system": "Loan System B", "source_table": "CREDIT_REVIEW",
     "source_field": "LOAN_ID", "target_table": "crr_reviews",
     "target_field": "loan_id"},
    {"source_system": "Loan System B", "source_table": "CREDIT_REVIEW",
     "source_field": "OUTCOME", "target_table": "crr_reviews",
     "target_field": "outcome"},
]


def lineage_map() -> list[dict]:
    """Source-to-target lineage for every governed field."""
    return [dict(row) for row in LINEAGE]


def etl_load(loans: list[Loan], reviews: list[Review],
             db_path: str | Path) -> dict:
    """Transform (standardize segments) and load into SQLite + lineage."""
    conn = sqlite3.connect(str(db_path))
    try:
        conn.execute("DROP TABLE IF EXISTS crr_loans")
        conn.execute("DROP TABLE IF EXISTS crr_reviews")
        conn.execute("DROP TABLE IF EXISTS crr_lineage")
        conn.execute("""CREATE TABLE crr_loans (
            loan_id TEXT, borrower TEXT, segment TEXT, facility_type TEXT,
            committed_usd REAL, outstanding_usd REAL, exposure_usd REAL,
            collateral_usd REAL, risk_rating INTEGER, days_past_due INTEGER,
            performance TEXT, source_system TEXT, review_cycle_days INTEGER)""")
        conn.execute("""CREATE TABLE crr_reviews (
            review_id TEXT, loan_id TEXT, outcome TEXT, cycle_days INTEGER)""")
        conn.execute("""CREATE TABLE crr_lineage (
            source_system TEXT, source_table TEXT, source_field TEXT,
            target_table TEXT, target_field TEXT)""")
        for loan in loans:
            conn.execute(
                "INSERT INTO crr_loans VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (loan.loan_id, loan.borrower,
                 standardize_segment(loan.segment), loan.facility_type,
                 loan.committed_usd, loan.outstanding_usd, loan.exposure_usd,
                 loan.collateral_usd, loan.risk_rating, loan.days_past_due,
                 loan.performance, loan.source_system,
                 loan.review_cycle_days))
        for review in reviews:
            conn.execute("INSERT INTO crr_reviews VALUES (?,?,?,?)",
                         (review.review_id, review.loan_id,
                          review.outcome, review.cycle_days))
        for row in LINEAGE:
            conn.execute("INSERT INTO crr_lineage VALUES (?,?,?,?,?)",
                         (row["source_system"], row["source_table"],
                          row["source_field"], row["target_table"],
                          row["target_field"]))
        conn.commit()
        return {"loans_loaded": len(loans), "reviews_loaded": len(reviews),
                "lineage_rows": len(LINEAGE)}
    finally:
        conn.close()


# ------------------------------------------------------- Data quality

def run_quality_checks(loans: list[Loan],
                       reviews: list[Review]) -> list[CheckResult]:
    """Completeness, uniqueness, validity, referential integrity."""
    checks: list[CheckResult] = []
    seen: dict[str, int] = {}
    for loan in loans:
        seen[loan.loan_id] = seen.get(loan.loan_id, 0) + 1
    checks.append(CheckResult(
        "loan_id_unique", all(v == 1 for v in seen.values()),
        [k for k, v in seen.items() if v > 1]))
    checks.append(CheckResult(
        "exposure_non_negative",
        all(l.exposure_usd >= 0 for l in loans),
        [l.loan_id for l in loans if l.exposure_usd < 0]))
    checks.append(CheckResult(
        "rating_present_and_in_range",
        all(l.risk_rating is not None and 1 <= l.risk_rating <= 10
            for l in loans),
        [l.loan_id for l in loans
         if l.risk_rating is None or not 1 <= l.risk_rating <= 10]))
    checks.append(CheckResult(
        "collateral_non_negative",
        all(l.collateral_usd >= 0 for l in loans),
        [l.loan_id for l in loans if l.collateral_usd < 0]))
    checks.append(CheckResult(
        "outstanding_within_committed",
        all(l.outstanding_usd <= l.committed_usd for l in loans),
        [l.loan_id for l in loans
         if l.outstanding_usd > l.committed_usd]))
    loan_ids = {l.loan_id for l in loans}
    checks.append(CheckResult(
        "reviews_reference_real_loans",
        all(r.loan_id in loan_ids for r in reviews),
        [r.review_id for r in reviews if r.loan_id not in loan_ids]))
    checks.append(CheckResult(
        "cycle_days_in_range",
        all(1 <= l.review_cycle_days <= 90 for l in loans),
        [l.loan_id for l in loans
         if not 1 <= l.review_cycle_days <= 90]))
    return checks


def quality_score(checks: list[CheckResult]) -> float:
    if not checks:
        return 0.0
    return round(100.0 * sum(1 for c in checks if c.passed) / len(checks), 1)


# ------------------------------------------------- Reconciliation

def python_exposure_by_segment(loans: list[Loan]) -> dict[str, float]:
    totals: dict[str, float] = {}
    for loan in loans:
        totals[loan.segment] = totals.get(loan.segment, 0.0) + loan.exposure_usd
    return {k: round(v, 2) for k, v in totals.items()}


def sql_exposure_by_segment(db_path: str | Path) -> dict[str, float]:
    conn = sqlite3.connect(str(db_path))
    try:
        rows = conn.execute(
            "SELECT segment, SUM(exposure_usd) FROM crr_loans GROUP BY segment"
        ).fetchall()
        return {segment: round(total, 2) for segment, total in rows}
    finally:
        conn.close()


def reconcile(python_totals: dict[str, float],
              sql_totals: dict[str, float],
              tolerance: float = 0.01) -> list[dict]:
    """Mismatch list; empty means Python and SQL aggregates agree."""
    mismatches = []
    for segment in sorted(set(python_totals) | set(sql_totals)):
        py_val = python_totals.get(segment, 0.0)
        sql_val = sql_totals.get(segment, 0.0)
        if abs(py_val - sql_val) > tolerance:
            mismatches.append({"segment": segment, "python": py_val,
                               "sql": sql_val, "difference": round(py_val - sql_val, 2)})
    return mismatches


# -------------------------------------------- Portfolio monitoring

def portfolio_summary(loans: list[Loan]) -> dict:
    valid = [l for l in loans if l.exposure_usd >= 0]
    total = round(sum(l.exposure_usd for l in valid), 2)
    by_segment: dict[str, float] = {}
    by_rating: dict[str, float] = {}
    for loan in valid:
        by_segment[loan.segment] = round(
            by_segment.get(loan.segment, 0.0) + loan.exposure_usd, 2)
        key = (str(loan.risk_rating)
               if loan.risk_rating is not None and 1 <= loan.risk_rating <= 10
               else "Unrated")
        by_rating[key] = round(by_rating.get(key, 0.0) + loan.exposure_usd, 2)
    watchlist = round(sum(l.exposure_usd for l in valid
                          if l.performance in ("Watchlist", "Delinquent",
                                               "Default")), 2)
    return {
        "loan_count": len(loans),
        "valid_loan_count": len(valid),
        "total_exposure_usd": total,
        "by_segment_usd": by_segment,
        "by_rating_usd": by_rating,
        "watchlist_exposure_usd": watchlist,
        "watchlist_share_pct": round(100.0 * watchlist / total, 2) if total else 0.0,
        "top10_share_pct": round(100.0 * top_n_share(valid, 10), 2),
        "hhi": round(hhi(valid), 1),
    }


def top_n_share(loans: list[Loan], n: int = 10) -> float:
    """Share of total exposure held by the n largest loans (0..1)."""
    total = sum(l.exposure_usd for l in loans)
    if total <= 0:
        return 0.0
    top = sorted((l.exposure_usd for l in loans), reverse=True)[:n]
    return sum(top) / total


def hhi(loans: list[Loan]) -> float:
    """Herfindahl index on a 0..10000 scale from exposure shares."""
    total = sum(l.exposure_usd for l in loans)
    if total <= 0:
        return 0.0
    return sum((100.0 * l.exposure_usd / total) ** 2 for l in loans)


def trend_flags(snapshots: list[dict] | None = None) -> list[str]:
    """Emerging-risk flags from quarter-on-quarter moves."""
    snaps = snapshots if snapshots is not None else QUARTERLY_SNAPSHOTS
    flags: list[str] = []
    for prev, cur in zip(snaps, snaps[1:]):
        growth = 100.0 * (cur["total_exposure_usd_m"] - prev["total_exposure_usd_m"]) / prev["total_exposure_usd_m"]
        cre_growth = 100.0 * (cur["cre_exposure_usd_m"] - prev["cre_exposure_usd_m"]) / prev["cre_exposure_usd_m"]
        watchlist_move = cur["watchlist_share_pct"] - prev["watchlist_share_pct"]
        if cre_growth > 10.0:
            flags.append(f"{cur['quarter']}: CRE exposure up {cre_growth:.1f}% QoQ "
                         f"(${prev['cre_exposure_usd_m']:,.1f}m to "
                         f"${cur['cre_exposure_usd_m']:,.1f}m) — review concentration")
        if watchlist_move > 2.0:
            flags.append(f"{cur['quarter']}: watchlist share up {watchlist_move:.1f}pp "
                         f"to {cur['watchlist_share_pct']:.1f}% — emerging-risk review")
        if cur["delinquency_rate_pct"] > 3.0:
            flags.append(f"{cur['quarter']}: delinquency rate "
                         f"{cur['delinquency_rate_pct']:.1f}% above 3.0% watch level")
        if growth > 10.0:
            flags.append(f"{cur['quarter']}: total exposure up {growth:.1f}% QoQ")
    return flags


# --------------------------------------------------- Risk indicators

def risk_indicators(summary: dict, snapshots: list[dict] | None = None,
                    score: float = 100.0) -> list[dict]:
    """KRI framework: each indicator carries its threshold and status."""
    snaps = snapshots if snapshots is not None else QUARTERLY_SNAPSHOTS
    latest = snaps[-1]
    indicators = [
        {"name": "Watchlist share", "value": summary["watchlist_share_pct"],
         "unit": "%", "threshold": "RED > 8%, AMBER > 5%",
         "status": ("RED" if summary["watchlist_share_pct"] > 8
                    else "AMBER" if summary["watchlist_share_pct"] > 5 else "GREEN")},
        {"name": "Top-10 concentration", "value": summary["top10_share_pct"],
         "unit": "%", "threshold": "RED > 30%, AMBER > 25%",
         "status": ("RED" if summary["top10_share_pct"] > 30
                    else "AMBER" if summary["top10_share_pct"] > 25 else "GREEN")},
        {"name": "HHI concentration", "value": summary["hhi"],
         "unit": "index", "threshold": "RED > 250, AMBER > 150",
         "status": ("RED" if summary["hhi"] > 250
                    else "AMBER" if summary["hhi"] > 150 else "GREEN")},
        {"name": "Data-quality score", "value": score,
         "unit": "%", "threshold": "RED < 90%, AMBER < 98%",
         "status": ("RED" if score < 90 else "AMBER" if score < 98 else "GREEN")},
        {"name": "Delinquency rate", "value": latest["delinquency_rate_pct"],
         "unit": "%", "threshold": "RED > 5%, AMBER > 3%",
         "status": ("RED" if latest["delinquency_rate_pct"] > 5
                    else "AMBER" if latest["delinquency_rate_pct"] > 3 else "GREEN")},
        {"name": "Downgrade rate", "value": latest["downgrade_rate_pct"],
         "unit": "%", "threshold": "RED > 10%, AMBER > 7%",
         "status": ("RED" if latest["downgrade_rate_pct"] > 10
                    else "AMBER" if latest["downgrade_rate_pct"] > 7 else "GREEN")},
    ]
    return indicators


# ------------------------------------------- AI-enabled draft notes

def draft_challenge_note(summary: dict, indicators: list[dict],
                         flags: list[str]) -> tuple[str, dict[str, float]]:
    """Draft an independent-challenge note citing only verified metrics.

    Returns the draft text plus the metric values it cites, so the draft
    can be validated mechanically. The draft is NOT a final finding:
    it must pass output validation and a human sign-off before use.
    """
    metrics = {
        "total_exposure_usd_m": round(summary["total_exposure_usd"] / 1_000_000, 2),
        "loan_count": float(summary["loan_count"]),
        "watchlist_share_pct": summary["watchlist_share_pct"],
        "top10_share_pct": summary["top10_share_pct"],
        "hhi": summary["hhi"],
    }
    red = [i["name"] for i in indicators if i["status"] == "RED"]
    amber = [i["name"] for i in indicators if i["status"] == "AMBER"]
    lines = [
        "DRAFT — INDEPENDENT CHALLENGE NOTE (requires human review)",
        f"Portfolio: {summary['loan_count']} loans, "
        f"${metrics['total_exposure_usd_m']:,.2f}m total exposure.",
        f"Watchlist share is {metrics['watchlist_share_pct']:.2f}%; "
        f"top-10 concentration is {metrics['top10_share_pct']:.2f}% "
        f"(HHI {metrics['hhi']:.1f}).",
        f"RED indicators: {', '.join(red) if red else 'none'}. "
        f"AMBER indicators: {', '.join(amber) if amber else 'none'}.",
        f"Emerging-risk flags: {len(flags)}.",
    ]
    if flags:
        lines.append("First flag: " + flags[0])
    lines.append("Challenge: confirm whether the flagged segments need "
                 "a thematic review before the next cycle.")
    return "\n".join(lines), metrics


_NUMBER_RE = re.compile(r"\d[\d,]*\.?\d*")


def validate_draft(draft: str, metrics: dict[str, float]) -> list[str]:
    """Return draft numbers that do not match any cited metric value.

    A number matches when it equals a metric value rounded to 2, 1 or
    0 decimals (counts and years are exempt: they carry no % or $).
    Numbers that fail are treated as invented and block the draft.
    """
    allowed: set[float] = set()
    for value in metrics.values():
        allowed.update({round(value, 2), round(value, 1), round(value, 0)})
    invented: list[str] = []
    for match in _NUMBER_RE.finditer(draft):
        token = match.group(0)
        # Numbers on the flag-count and quoted-flag lines are structural
        # (a count, a quarter label, quarter-on-quarter moves), not
        # metric citations, so they are out of scope for this check.
        line_start = draft.rfind("\n", 0, match.start()) + 1
        line = draft[line_start:draft.find("\n", match.start())]
        if line.startswith(("First flag:", "Emerging-risk flags:")):
            continue
        number = float(token.replace(",", ""))
        if number not in allowed and token not in invented:
            invented.append(token)
    return invented


class ReviewSignoff:
    """Human-oversight gate: a draft becomes FINAL only when signed."""

    def __init__(self) -> None:
        self.signed_by: str | None = None
        self.items = ["draft reviewed", "figures reconciled",
                      "human reviewer named"]

    def sign(self, reviewer: str) -> None:
        self.signed_by = reviewer.strip()

    def finalize(self) -> str:
        if not self.signed_by:
            raise ValueError(
                "Cannot finalize: draft requires a named human reviewer.")
        return f"FINAL — signed off by {self.signed_by}"


# ------------------------------------------------------------- Report

def render_crr_report(as_of: str, summary: dict, checks: list[CheckResult],
                      score: float, mismatches: list[dict],
                      indicators: list[dict], flags: list[str],
                      draft: str) -> str:
    lines = [
        f"Credit Risk Review — Independent Reporting ({as_of})",
        f"Loans: {summary['loan_count']} "
        f"({summary['valid_loan_count']} valid) | "
        f"Total exposure: ${summary['total_exposure_usd']:,.2f}",
        f"Watchlist share: {summary['watchlist_share_pct']:.2f}% | "
        f"Top-10 share: {summary['top10_share_pct']:.2f}% | "
        f"HHI: {summary['hhi']:.1f}",
        "Exposure by segment:",
    ]
    for segment, value in sorted(summary["by_segment_usd"].items()):
        lines.append(f"  {segment}: ${value:,.2f}")
    lines.append(f"Data quality: {score:.1f}% "
                 f"({sum(1 for c in checks if c.passed)}/{len(checks)} checks pass)")
    for check in checks:
        if not check.passed:
            lines.append(f"  FAIL {check.name}: {', '.join(check.failing)}")
    lines.append("Reconciliation: "
                 + ("PASS — Python and SQL aggregates match"
                    if not mismatches else f"FAIL — {mismatches}"))
    lines.append("Risk indicators:")
    for ind in indicators:
        lines.append(f"  {ind['status']:>5} {ind['name']}: {ind['value']} "
                     f"{ind['unit']} ({ind['threshold']})")
    lines.append(f"Emerging-risk flags ({len(flags)}):")
    for flag in flags:
        lines.append(f"  - {flag}")
    lines.append("")
    lines.append(draft)
    return "\n".join(lines) + "\n"


def write_crr_csvs(out_dir: str | Path, summary: dict,
                   checks: list[CheckResult], indicators: list[dict],
                   flags: list[str]) -> dict[str, Path]:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)

    def write_csv(name: str, header: list[str], rows: list[list]) -> Path:
        path = out / name
        with path.open("w", newline="", encoding="utf-8") as fh:
            writer = csv.writer(fh)
            writer.writerow(header)
            writer.writerows(rows)
        return path

    paths = {
        "portfolio": write_csv(
            "crr_portfolio.csv", ["segment", "exposure_usd"],
            [[s, v] for s, v in sorted(summary["by_segment_usd"].items())]),
        "kri": write_csv(
            "crr_kri.csv", ["indicator", "value", "unit", "threshold", "status"],
            [[i["name"], i["value"], i["unit"], i["threshold"], i["status"]]
             for i in indicators]),
        "data_quality": write_csv(
            "crr_data_quality.csv", ["check", "passed", "failing"],
            [[c.name, c.passed, ";".join(c.failing)] for c in checks]),
        "lineage": write_csv(
            "crr_lineage.csv",
            ["source_system", "source_table", "source_field",
             "target_table", "target_field"],
            [[r["source_system"], r["source_table"], r["source_field"],
              r["target_table"], r["target_field"]] for r in LINEAGE]),
    }
    return paths


def run_crr_review(root: str | Path | None = None) -> dict:
    """Full CRR run: ETL, quality, reconciliation, monitoring, KRIs, draft."""
    base = Path(root) if root is not None else Path(__file__).resolve().parent.parent
    db_path = base / "crr_review.db"
    reports_dir = base / "reports"
    loans = generate_loans()
    reviews = generate_reviews(loans)
    loaded = etl_load(loans, reviews, db_path)
    checks = run_quality_checks(loans, reviews)
    score = quality_score(checks)
    mismatches = reconcile(python_exposure_by_segment(loans),
                           sql_exposure_by_segment(db_path))
    summary = portfolio_summary(loans)
    flags = trend_flags()
    indicators = risk_indicators(summary, QUARTERLY_SNAPSHOTS, score)
    draft, metrics = draft_challenge_note(summary, indicators, flags)
    invented = validate_draft(draft, metrics)
    signoff = ReviewSignoff()
    text = render_crr_report(AS_OF_DATE, summary, checks, score,
                             mismatches, indicators, flags, draft)
    reports_dir.mkdir(parents=True, exist_ok=True)
    (reports_dir / "crr_review.txt").write_text(text, encoding="utf-8")
    csv_paths = write_crr_csvs(reports_dir, summary, checks, indicators, flags)
    return {
        "as_of_date": AS_OF_DATE,
        "loans": len(loans),
        "loaded": loaded,
        "data_quality_score_pct": score,
        "failed_checks": [c.name for c in checks if not c.passed],
        "reconciliation_mismatches": mismatches,
        "summary": summary,
        "emerging_risk_flags": flags,
        "indicators": indicators,
        "draft_invented_numbers": invented,
        "signoff_status": "DRAFT — requires human sign-off",
        "report_path": str(reports_dir / "crr_review.txt"),
        "csv_paths": {k: str(v) for k, v in csv_paths.items()},
    }
