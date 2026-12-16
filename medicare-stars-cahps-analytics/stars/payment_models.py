"""Value-based payment model analytics over synthetic claims + eligibility.

Added Dec 16, 2026 for the UnitedHealth Group / Optum Serve (Lewin)
Health Data Analytics Research Consultant shape of work: quantitative
analysis for Medicare/Medicaid payment models, financial and trend
analysis, quality metrics, econometrics, ROI, and simulation.

Honest scope: every member, claim, and dollar here is synthetic and
seeded. No real Medicare, Medicaid, CMS, UHG, Optum, or Lewin data is
used, and nothing here claims healthcare employment or knowledge of
real Medicare payment methodology. SQLite stands in for a claims /
eligibility warehouse; the SQL is standard aggregate SQL of the kind
also written in SAS Proc SQL. No SAS code runs here.
"""
from __future__ import annotations

import random
import sqlite3
import statistics

PROGRAMS = ("Medicare", "Medicaid")
CLAIM_TYPES = ("inpatient", "outpatient", "professional", "pharmacy")


def generate_eligibility(n_members: int = 400, months: int = 12, seed: int = 16):
    """Synthetic member-month eligibility rows."""
    rng = random.Random(seed)
    rows = []
    for m in range(n_members):
        program = PROGRAMS[m % 2]
        risk = round(rng.uniform(0.4, 2.2), 3)  # synthetic risk score
        chronic = rng.randint(0, 5)
        for month in range(1, months + 1):
            rows.append({
                "member_id": f"M{m:04d}", "program": program,
                "month": month, "risk_score": risk,
                "chronic_count": chronic, "member_months": 1,
            })
    return rows


def generate_claims(eligibility, seed: int = 17, intervention_start: int = 7):
    """Synthetic claims; treated program gets a payment-model effect later.

    Medicaid members are the synthetic 'treated' group: from
    intervention_start their paid amounts are scaled by 0.92, so a
    difference-in-differences estimate has a real (seeded) effect to find.
    """
    rng = random.Random(seed)
    claims = []
    cid = 0
    for e in eligibility:
        # claim probability rises with risk / chronic conditions
        p = min(0.15 + 0.12 * e["risk_score"] + 0.05 * e["chronic_count"], 0.9)
        if rng.random() > p:
            continue
        base = rng.lognormvariate(6.0, 0.7) * e["risk_score"]
        paid = base
        if e["program"] == "Medicaid" and e["month"] >= intervention_start:
            paid *= 0.92
        claims.append({
            "claim_id": f"C{cid:06d}", "member_id": e["member_id"],
            "program": e["program"], "month": e["month"],
            "claim_type": CLAIM_TYPES[cid % len(CLAIM_TYPES)],
            "paid_amount": round(paid, 2),
            "risk_score": e["risk_score"],
        })
        cid += 1
    return claims


def load_warehouse(eligibility, claims) -> sqlite3.Connection:
    """Load synthetic rows into an in-memory warehouse (SQLite stand-in)."""
    con = sqlite3.connect(":memory:")
    con.execute("CREATE TABLE eligibility (member_id TEXT, program TEXT, "
                "month INTEGER, risk_score REAL, chronic_count INTEGER, "
                "member_months INTEGER)")
    con.execute("CREATE TABLE claims (claim_id TEXT, member_id TEXT, "
                "program TEXT, month INTEGER, claim_type TEXT, "
                "paid_amount REAL, risk_score REAL)")
    con.executemany(
        "INSERT INTO eligibility VALUES (:member_id,:program,:month,"
        ":risk_score,:chronic_count,:member_months)", eligibility)
    con.executemany(
        "INSERT INTO claims VALUES (:claim_id,:member_id,:program,:month,"
        ":claim_type,:paid_amount,:risk_score)", claims)
    return con


def pmpm_trend(con: sqlite3.Connection):
    """Paid per member per month by program and month (SQL aggregate).

    PMPM = total paid / member-months. This is the financial/trend
    series a payment-model evaluation plots before any modeling.
    """
    cur = con.execute("""
        SELECT e.program, e.month,
               SUM(e.member_months) AS member_months,
               COALESCE(SUM(c.paid_amount), 0) AS paid
        FROM eligibility e
        LEFT JOIN claims c
          ON c.member_id = e.member_id AND c.month = e.month
        GROUP BY e.program, e.month
        ORDER BY e.program, e.month
    """)
    return [{"program": p, "month": m, "member_months": mm,
             "paid": round(paid, 2), "pmpm": round(paid / mm, 2) if mm else 0.0}
            for p, m, mm, paid in cur.fetchall()]


def trend_growth(trend, program: str):
    """First-half vs second-half mean PMPM growth for one program."""
    vals = [r["pmpm"] for r in trend if r["program"] == program]
    if len(vals) < 2:
        raise ValueError("need at least two months")
    half = len(vals) // 2
    first, second = statistics.mean(vals[:half]), statistics.mean(vals[half:])
    return {"program": program, "first_half_pmpm": round(first, 2),
            "second_half_pmpm": round(second, 2),
            "growth_pct": round(100.0 * (second - first) / first, 2) if first else 0.0}


def risk_adjusted_pmpm(trend, eligibility):
    """Divide PMPM by mean risk score so programs compare fairly."""
    risk = {}
    for prog in PROGRAMS:
        scores = [e["risk_score"] for e in eligibility if e["program"] == prog]
        risk[prog] = statistics.mean(scores) if scores else 1.0
    out = []
    for r in trend:
        out.append({**r, "mean_risk": round(risk[r["program"]], 3),
                    "risk_adj_pmpm": round(r["pmpm"] / risk[r["program"]], 2)})
    return out


def difference_in_differences(trend, treated="Medicaid", control="Medicare",
                              intervention_start=7):
    """DiD estimate of the payment-model effect on PMPM (econometrics).

    (treated post - treated pre) - (control post - control pre).
    Negative means the treated program's PMPM fell relative to control.
    """
    def mean_pmpm(prog, post):
        vals = [r["pmpm"] for r in trend if r["program"] == prog
                and (r["month"] >= intervention_start) == post]
        return statistics.mean(vals)
    t_pre, t_post = mean_pmpm(treated, False), mean_pmpm(treated, True)
    c_pre, c_post = mean_pmpm(control, False), mean_pmpm(control, True)
    did = (t_post - t_pre) - (c_post - c_pre)
    return {"treated": treated, "control": control,
            "treated_pre": round(t_pre, 2), "treated_post": round(t_post, 2),
            "control_pre": round(c_pre, 2), "control_post": round(c_post, 2),
            "did_pmpm": round(did, 2),
            "did_pct_of_treated_pre": round(100.0 * did / t_pre, 2) if t_pre else 0.0}


def roi_analysis(did, treated_member_months_post: int, program_cost: float):
    """Return on investment: gross savings from DiD minus program cost."""
    if program_cost <= 0:
        raise ValueError("program_cost must be positive")
    gross = -did["did_pmpm"] * treated_member_months_post
    net = gross - program_cost
    return {"gross_savings": round(gross, 2), "program_cost": program_cost,
            "net_savings": round(net, 2),
            "roi_ratio": round(net / program_cost, 3)}


def quality_metrics(claims, eligibility):
    """Simple quality/utilization metrics with explicit denominators."""
    members = {e["member_id"] for e in eligibility}
    mm = sum(e["member_months"] for e in eligibility)
    by_type = {}
    for c in claims:
        by_type[c["claim_type"]] = by_type.get(c["claim_type"], 0) + 1
    return {
        "members": len(members), "member_months": mm,
        "claims": len(claims),
        "claims_per_1000_member_months": round(1000.0 * len(claims) / mm, 2) if mm else 0.0,
        "paid_total": round(sum(c["paid_amount"] for c in claims), 2),
        "claims_by_type": dict(sorted(by_type.items())),
    }


def simulate_payment_scenario(trend, program="Medicaid", savings_pct=5.0,
                              months_ahead=12):
    """Simulation: project PMPM if a payment model saves savings_pct.

    Baseline holds the last observed PMPM flat (stated assumption);
    scenario applies the percentage reduction. Returns both series so
    a report can show the gap, not just a headline number.
    """
    vals = [r["pmpm"] for r in trend if r["program"] == program]
    if not vals:
        raise ValueError("no trend for program")
    base = vals[-1]
    return [{"month_ahead": i + 1, "baseline_pmpm": round(base, 2),
             "scenario_pmpm": round(base * (1 - savings_pct / 100.0), 2)}
            for i in range(months_ahead)]


def spec_documentation():
    """Detailed specification of data processing / analytical steps."""
    return [
        "Eligibility: one row per synthetic member-month; member_months=1.",
        "Claims: synthetic paid amounts, lognormal base scaled by risk score.",
        "PMPM = SUM(paid_amount) / SUM(member_months) by program and month (SQL).",
        "Risk adjustment divides PMPM by the program mean risk score.",
        "DiD compares treated vs control PMPM change pre/post intervention.",
        "ROI = (-DiD PMPM x treated post member-months - cost) / cost.",
        "Simulation holds last PMPM flat; scenario applies stated savings %.",
        "Quality metrics state numerator and denominator explicitly.",
    ]
