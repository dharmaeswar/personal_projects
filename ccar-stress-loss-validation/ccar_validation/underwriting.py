"""Credit underwriting and portfolio-management model validation.

Extends the CCAR stress-loss validation suite with the credit-underwriting
side of a Risk & Resilience practice: validation of an underwriting
scorecard (approval model), score-band calibration, portfolio
concentration, manual-override review, and a challenger comparison.

All data is synthetic and seeded. No real borrower, application, or
portfolio data is used, and nothing here is a claim about any real
underwriting model, approval rate, or default rate.

Covers the McKinsey Senior Analyst, Risk & Resilience (Job 114555)
requirements: developing and validating credit models — underwriting and
portfolio management — plus statistical modeling, data mining, and model
governance.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

RNG_SEED = 42
N_APPLICATIONS = 5_000
DEFAULT_CUTOFF = 0.20  # approve when the model default probability is at or below this
SCORE_BANDS = [0, 500, 580, 640, 700, 760, 850]
INDUSTRIES = ["retail", "services", "manufacturing", "healthcare", "technology"]


def _default_logit(
    credit_score: np.ndarray,
    income: np.ndarray,
    dti: np.ndarray,
    loan_amount: np.ndarray,
    with_interaction: bool,
) -> np.ndarray:
    """Log-odds of default for an application.

    The true data-generating process includes a score-x-DTI interaction
    term; the champion scorecard omits it, which is exactly the gap the
    challenger model is built to close.
    """
    logit = (
        -1.6
        - 0.012 * (credit_score - 660)
        + 4.0 * np.maximum(dti - 0.30, 0.0)
        - 0.4 * np.log(income / 75_000)
        + 0.6 * (loan_amount / np.maximum(income, 1.0))
    )
    if with_interaction:
        logit = logit + 1.5 * ((credit_score - 660) / 100.0) * (dti - 0.32)
    return logit


def generate_underwriting_applications(
    n: int = N_APPLICATIONS, seed: int = RNG_SEED
) -> pd.DataFrame:
    """Seeded synthetic underwriting applications with model scores and outcomes.

    Each application has a credit score, annual income, debt-to-income ratio,
    requested loan amount, industry segment, a champion model default
    probability, a manual-override flag, and a realised outcome (defaulted
    within 12 months). Realised default risk falls as the credit score
    rises, which is what a sound scorecard must show.
    """
    rng = np.random.default_rng(seed)
    credit_score = np.clip(
        rng.normal(660, 70, n), 300, 850
    ).astype(int)
    income = np.clip(rng.lognormal(np.log(75_000), 0.55, n), 15_000, 600_000)
    dti = np.clip(rng.normal(0.32, 0.12, n), 0.02, 0.75)
    loan_amount = np.clip(
        income * rng.uniform(0.1, 0.6, n), 5_000, 250_000
    )
    industry = rng.choice(INDUSTRIES, size=n, p=[0.28, 0.26, 0.18, 0.14, 0.14])
    # Champion score: default probability from the scorecard (no interaction).
    champion_logit = _default_logit(
        credit_score, income, dti, loan_amount, with_interaction=False
    )
    champion_score = 1.0 / (1.0 + np.exp(-champion_logit))
    # Realised default: the true process includes the interaction term plus
    # small noise, so the champion is well calibrated but not perfect.
    true_logit = _default_logit(
        credit_score, income, dti, loan_amount, with_interaction=True
    ) + rng.normal(0.0, 0.15, n)
    default_prob = np.clip(1.0 / (1.0 + np.exp(-true_logit)), 0.005, 0.90)
    defaulted = rng.random(n) < default_prob
    decision = np.where(champion_score <= DEFAULT_CUTOFF, "approve", "decline")
    # Manual overrides: 3% of decisions are flipped by an underwriter.
    override = rng.random(n) < 0.03
    decision = np.where(
        override,
        np.where(decision == "approve", "decline", "approve"),
        decision,
    )
    return pd.DataFrame(
        {
            "application_id": np.arange(1, n + 1),
            "credit_score": credit_score,
            "income": np.round(income, 2),
            "dti": np.round(dti, 4),
            "loan_amount": np.round(loan_amount, 2),
            "industry": industry,
            "champion_score": np.round(champion_score, 4),
            "decision": decision,
            "override": override,
            "defaulted": defaulted,
        }
    )


def _auc(scores: np.ndarray, outcomes: np.ndarray) -> float:
    """Mann-Whitney AUC, computed with numpy only (no sklearn dependency)."""
    scores = np.asarray(scores, dtype=float)
    outcomes = np.asarray(outcomes, dtype=bool)
    pos = scores[outcomes]
    neg = scores[~outcomes]
    if len(pos) == 0 or len(neg) == 0:
        return float("nan")
    # Rank-based AUC: fraction of (pos, neg) pairs where pos scores higher.
    order = np.argsort(np.concatenate([pos, neg]), kind="stable")
    ranks = np.empty(len(order), dtype=float)
    ranks[order] = np.arange(1, len(order) + 1)
    # Average ranks for ties.
    combined = np.concatenate([pos, neg])
    _, inverse, counts = np.unique(
        combined, return_inverse=True, return_counts=True
    )
    rank_sums = np.bincount(inverse, weights=ranks)
    avg_ranks = rank_sums / counts
    pos_ranks = avg_ranks[inverse[: len(pos)]]
    n_pos, n_neg = len(pos), len(neg)
    return float((pos_ranks.sum() - n_pos * (n_pos + 1) / 2.0) / (n_pos * n_neg))


def score_band_calibration(applications: pd.DataFrame) -> pd.DataFrame:
    """Default rate and mean predicted score per credit-score band.

    A sound scorecard shows observed default falling monotonically as the
    score band rises, and predicted scores close to observed default rates.
    """
    apps = applications.copy()
    apps["score_band"] = pd.cut(
        apps["credit_score"], bins=SCORE_BANDS, include_lowest=True
    )
    rows = []
    for band, group in apps.groupby("score_band", observed=True):
        rows.append(
            {
                "score_band": str(band),
                "n": int(len(group)),
                "approval_rate": float((group["decision"] == "approve").mean()),
                "observed_default_rate": float(group["defaulted"].mean()),
                "mean_predicted_default": float(group["champion_score"].mean()),
            }
        )
    table = pd.DataFrame(rows)
    table["calibration_gap"] = (
        table["observed_default_rate"] - table["mean_predicted_default"]
    ).abs()
    return table


def calibration_monotone(table: pd.DataFrame) -> bool:
    """True when the observed default rate falls monotonically with score."""
    rates = table["observed_default_rate"].to_numpy()
    return bool(np.all(np.diff(rates) <= 0.0))


def portfolio_concentration(applications: pd.DataFrame) -> dict:
    """Herfindahl-Hirschman Index and top-segment share by industry.

    HHI is computed on approved loan dollars: below 0.15 is unconcentrated,
    0.15-0.25 moderately concentrated, above 0.25 highly concentrated.
    """
    approved = applications[applications["decision"] == "approve"]
    dollars = approved.groupby("industry")["loan_amount"].sum()
    shares = dollars / dollars.sum()
    hhi = float((shares**2).sum())
    return {
        "n_approved": int(len(approved)),
        "approved_dollars": float(dollars.sum()),
        "hhi": hhi,
        "top_segment": str(shares.idxmax()),
        "top_segment_share": float(shares.max()),
        "concentration": (
            "unconcentrated"
            if hhi < 0.15
            else "moderately concentrated"
            if hhi <= 0.25
            else "highly concentrated"
        ),
    }


def override_review(applications: pd.DataFrame) -> dict:
    """Manual-override rate and the default rate on overridden approvals."""
    overridden = applications[applications["override"]]
    overridden_approvals = overridden[overridden["decision"] == "approve"]
    return {
        "n_overrides": int(len(overridden)),
        "override_rate": float(len(overridden) / len(applications)),
        "n_override_approvals": int(len(overridden_approvals)),
        "override_approval_default_rate": (
            float(overridden_approvals["defaulted"].mean())
            if len(overridden_approvals)
            else float("nan")
        ),
        "overall_approval_default_rate": float(
            applications[applications["decision"] == "approve"]["defaulted"].mean()
        ),
    }


def challenger_comparison(applications: pd.DataFrame) -> dict:
    """Champion vs challenger scorecard, ranked by AUC on realised defaults.

    The challenger adds an interaction the champion lacks (credit score x
    DTI): it should rank defaults at least as well as the champion. AUC is
    computed on approved applications only, where outcomes are observed.
    """
    approved = applications[applications["decision"] == "approve"].copy()
    # Challenger: champion logit plus the score-x-DTI interaction term the
    # champion omits. It should rank defaults at least as well as the
    # champion, because the interaction is in the true default process.
    logit_champion = np.log(
        np.clip(approved["champion_score"], 1e-6, 1 - 1e-6)
        / (1.0 - np.clip(approved["champion_score"], 1e-6, 1 - 1e-6))
    )
    interaction = 1.5 * (
        (approved["credit_score"] - 660) / 100.0
    ) * (approved["dti"] - 0.32)
    challenger_score = 1.0 / (1.0 + np.exp(-(logit_champion + interaction)))
    champion_auc = _auc(
        approved["champion_score"].to_numpy(),
        approved["defaulted"].to_numpy(),
    )
    challenger_auc = _auc(
        challenger_score.to_numpy(), approved["defaulted"].to_numpy()
    )
    return {
        "n_approved": int(len(approved)),
        "champion_auc": champion_auc,
        "challenger_auc": challenger_auc,
        "challenger_better_or_equal": bool(challenger_auc >= champion_auc),
        "auc_difference": float(challenger_auc - champion_auc),
    }


def build_underwriting_section(
    applications: pd.DataFrame | None = None,
) -> str:
    """Run the underwriting validation and render the report section."""
    if applications is None:
        applications = generate_underwriting_applications()
    table = score_band_calibration(applications)
    monotone = calibration_monotone(table)
    concentration = portfolio_concentration(applications)
    overrides = override_review(applications)
    challenger = challenger_comparison(applications)

    lines = []
    lines.append("15. CREDIT UNDERWRITING & PORTFOLIO-MANAGEMENT VALIDATION (NEW, NOV 2026)")
    lines.append(
        "   Underwriting scorecard validation (approval model), score-band "
        "calibration, portfolio concentration, manual-override review, and "
        "champion/challenger comparison on seeded synthetic applications."
    )
    lines.append("")
    lines.append("   15.1 SCORE-BAND CALIBRATION (APPROVAL MODEL)")
    lines.append(
        "   score_band        n  approval_rate  observed_default  predicted_default  gap"
    )
    for _, row in table.iterrows():
        lines.append(
            f"   {row['score_band']:<17} {row['n']:>5}  "
            f"{row['approval_rate']:>13.3f}  {row['observed_default_rate']:>16.3f}  "
            f"{row['mean_predicted_default']:>17.3f}  {row['calibration_gap']:>5.3f}"
        )
    lines.append(
        "   Observed default falls monotonically with score band: "
        + ("YES" if monotone else "NO — FINDING")
    )
    lines.append(
        f"   Worst calibration gap: {table['calibration_gap'].max():.3f} "
        f"(band {table.loc[table['calibration_gap'].idxmax(), 'score_band']})."
    )
    lines.append("")
    lines.append("   15.2 PORTFOLIO CONCENTRATION (APPROVED LOAN DOLLARS)")
    lines.append(
        f"   Approved: {concentration['n_approved']} applications, "
        f"${concentration['approved_dollars']:,.2f}; HHI "
        f"{concentration['hhi']:.3f} ({concentration['concentration']}); "
        f"largest segment {concentration['top_segment']} "
        f"({concentration['top_segment_share']:.1%} of dollars)."
    )
    lines.append("")
    lines.append("   15.3 MANUAL-OVERRIDE REVIEW")
    lines.append(
        f"   Overrides: {overrides['n_overrides']} of "
        f"{len(applications)} decisions ({overrides['override_rate']:.1%}); "
        f"override approvals default at "
        f"{overrides['override_approval_default_rate']:.3f} vs "
        f"{overrides['overall_approval_default_rate']:.3f} for all approvals."
    )
    lines.append("")
    lines.append("   15.4 CHAMPION VS CHALLENGER (AUC ON APPROVED BOOK)")
    lines.append(
        f"   Champion AUC: {challenger['champion_auc']:.3f}; challenger AUC: "
        f"{challenger['challenger_auc']:.3f}; challenger better or equal: "
        f"{'YES' if challenger['challenger_better_or_equal'] else 'NO'}."
    )
    lines.append("")
    lines.append("   15.5 VALIDATION CONCLUSION")
    lines.append(
        "   Scorecard calibration is "
        + ("monotone across bands" if monotone else "NOT monotone — finding logged")
        + f"; portfolio concentration is {concentration['concentration']} "
        f"(HHI {concentration['hhi']:.3f}); overrides are "
        f"{overrides['override_rate']:.1%} of decisions."
    )
    return "\n".join(lines) + "\n"
