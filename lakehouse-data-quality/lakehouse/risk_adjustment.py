"""Risk-adjustment scoring over the lakehouse, for a healthcare data role.

Mirrors the workload a health-plan data engineering team runs for
risk adjustment: member enrollment and diagnosis feeds land in bronze,
are cleaned and de-identified in silver, and gold carries a
point-in-time risk score per member that actuaries and CMS submissions
can reconcile and audit.

- **De-identification (PHI handling)** — bronze carries synthetic member
  identifiers only inside the pipeline. Silver keeps a one-way hashed
  member key (SHA-256 of member id + salt) and drops names and dates of
  birth entirely: the minimum-necessary pattern a HIPAA-governed
  pipeline applies before data leaves the raw layer. All data is
  synthetic and seeded; no real member, patient, or PHI data is used,
  and nothing here is a claim about any real health plan or person.
- **SCD Type 2 member dimension** — a plan change closes the current
  row and opens a new one, so the member's plan on any past date is
  recoverable (``build_member_dim_scd2`` -> the Delta Lake SCD2 pattern
  in ``lakehouse.delta.scd2_apply``).
- **Point-in-time risk score** — ``score_as_of`` scores each member
  enrolled on the as-of date from diagnoses inside a 12-month lookback
  window ending on that date: base 0.500 plus one illustrative weight
  per diagnosis category. The weights are illustrative demo values, NOT
  real CMS-HCC coefficients, and the README says so.
- **Reconciliation** — the gold score total must tie back to the silver
  diagnoses used in the window, and every score run writes an audit
  entry (run id, as-of date, members scored, diagnoses used, total
  score), so a submitted number traces to its inputs.
- **REST shape** — ``scores_payload`` builds the JSON body a read API
  would return for the scores (the ``databricks-claims-data-platform``
  API pattern); it is a payload shape, not a running server.

This runs locally with pandas + Parquet — no Spark cluster, Databricks
runtime, or AWS service is involved. Each step names the Spark / AWS
operation it mirrors: de-identification -> a Spark ``withColumn`` hash
+ ``drop`` in a Databricks notebook; SCD2 -> Delta MERGE; scoring ->
a PySpark ``groupBy`` aggregate over a 12-month window; the gold table
-> a Delta table on S3 (bronze / silver / gold prefixes) written by a
Glue-style ETL job.
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

AS_OF = pd.Timestamp("2026-11-29")
PIT_DATE = pd.Timestamp("2026-06-30")
LOOKBACK_MONTHS = 12
BASE_SCORE = 0.500
SALT = "lakehouse-demo"

N_MEMBERS = 40
PLANS = ["MA-PPO", "MA-HMO", "PDP"]

# Illustrative diagnosis-category weights for the demo. These are NOT
# real CMS-HCC coefficients; they only make the scoring arithmetic
# checkable. Real coefficients come from the CMS model, not this file.
HCC_WEIGHTS = {
    "HCC8": 2.300,   # Metastatic cancer
    "HCC18": 0.368,  # Diabetes with chronic complications
    "HCC19": 0.104,  # Diabetes without complication
    "HCC22": 0.273,  # Morbid obesity
    "HCC47": 0.566,  # Protein-calorie malnutrition
    "HCC77": 0.634,  # Multiple sclerosis
    "HCC85": 0.331,  # Congestive heart failure
    "HCC96": 0.268,  # Specified heart arrhythmias
    "HCC111": 0.328, # COPD
    "HCC138": 0.289, # Chronic kidney disease, stage 4
}

# (reason, count) pairs describing each planted violation.
PLANTED_VIOLATIONS = {
    "unknown_member": 2,
    "future_service_date": 1,
    "invalid_hcc_code": 1,
    "duplicate_diag_id": 1,
    "after_disenrollment": 1,
}


def _rng(seed: int = 42) -> np.random.Generator:
    return np.random.default_rng(seed)


def _hash_member_key(member_id: str, salt: str = SALT) -> str:
    return hashlib.sha256(f"{salt}:{member_id}".encode()).hexdigest()[:16]


def generate_members(seed: int = 42) -> pd.DataFrame:
    """Seeded synthetic enrollment: 40 members, 8 with a mid-year plan change."""
    rng = _rng(seed)
    enroll_start = pd.to_datetime(
        rng.choice(pd.date_range("2025-01-01", "2025-12-31"), size=N_MEMBERS)
    )
    # 6 members disenroll mid-2026; the rest stay enrolled through 2026.
    enroll_end = pd.Series(pd.Timestamp("2026-12-31"), index=range(N_MEMBERS))
    for i in rng.choice(N_MEMBERS, size=6, replace=False):
        enroll_end[i] = pd.Timestamp("2026-06-30")
    members = pd.DataFrame(
        {
            "member_id": [f"M{i:03d}" for i in range(1, N_MEMBERS + 1)],
            "full_name": [f"Member {i}" for i in range(1, N_MEMBERS + 1)],
            "date_of_birth": pd.to_datetime(
                rng.choice(pd.date_range("1940-01-01", "1990-12-31"), size=N_MEMBERS)
            ),
            "plan": rng.choice(PLANS, size=N_MEMBERS),
            "enroll_start": enroll_start,
            "enroll_end": enroll_end,
        }
    )
    # 8 members change plan on 2026-07-01; the change is recorded so the
    # SCD2 dimension can close one row and open another.
    changers = rng.choice(N_MEMBERS, size=8, replace=False)
    new_plans = []
    for i in range(N_MEMBERS):
        if i in changers:
            choices = [p for p in PLANS if p != members.loc[i, "plan"]]
            new_plans.append(str(rng.choice(choices)))
        else:
            new_plans.append(None)
    members["plan_change_date"] = pd.Series(
        [pd.Timestamp("2026-07-01") if p is not None else pd.NaT for p in new_plans]
    )
    members["plan_after_change"] = pd.Series(new_plans, dtype=object)
    return members


def generate_diagnoses(members: pd.DataFrame, seed: int = 42) -> pd.DataFrame:
    """Seeded synthetic diagnoses, with 6 planted bad rows to quarantine."""
    rng = _rng(seed + 1)
    codes = list(HCC_WEIGHTS)
    rows = []
    diag_n = 0
    for _, m in members.iterrows():
        # Good rows stay inside the member's enrollment window, so only
        # the planted rows below are quarantined.
        window_end = min(pd.Timestamp(m["enroll_end"]), pd.Timestamp("2026-11-15"))
        for _ in range(int(rng.integers(0, 5))):
            diag_n += 1
            rows.append(
                {
                    "diag_id": f"D{diag_n:04d}",
                    "member_id": m["member_id"],
                    "hcc_code": str(rng.choice(codes)),
                    "service_date": pd.Timestamp(
                        rng.choice(
                            pd.date_range(m["enroll_start"], window_end)
                        )
                    ),
                    "source_system": str(rng.choice(["claims", "encounter", "lab"])),
                }
            )
    bad = [
        # Unknown member (2).
        {"diag_id": "DX01", "member_id": "M999", "hcc_code": "HCC19",
         "service_date": pd.Timestamp("2026-03-10"), "source_system": "claims"},
        {"diag_id": "DX02", "member_id": "M998", "hcc_code": "HCC85",
         "service_date": pd.Timestamp("2026-05-20"), "source_system": "encounter"},
        # Future service date (1).
        {"diag_id": "DX03", "member_id": "M001", "hcc_code": "HCC19",
         "service_date": pd.Timestamp("2027-02-01"), "source_system": "claims"},
        # Invalid HCC code (1).
        {"diag_id": "DX04", "member_id": "M002", "hcc_code": "HCC999",
         "service_date": pd.Timestamp("2026-04-11"), "source_system": "lab"},
        # Duplicate diag_id (1): same id as the first good row.
        {"diag_id": rows[0]["diag_id"], "member_id": "M003", "hcc_code": "HCC22",
         "service_date": pd.Timestamp("2026-01-15"), "source_system": "claims"},
        # Service after disenrollment (1): M-member enrolled only to 2026-06-30.
        {"diag_id": "DX06", "member_id": _first_disenrolled(members),
         "hcc_code": "HCC111", "service_date": pd.Timestamp("2026-09-05"),
         "source_system": "encounter"},
    ]
    return pd.DataFrame(rows + bad)


def _first_disenrolled(members: pd.DataFrame) -> str:
    row = members[members["enroll_end"] < pd.Timestamp("2026-12-31")].iloc[0]
    return str(row["member_id"])


def deidentify_members(members: pd.DataFrame, salt: str = SALT) -> pd.DataFrame:
    """Replace direct identifiers with a one-way hashed key (PHI handling).

    Silver keeps only ``member_key`` (SHA-256 of member id + salt, first
    16 hex chars), plan and enrollment dates. Names and dates of birth
    never leave the bronze layer.
    """
    out = members[["member_id", "plan", "enroll_start", "enroll_end"]].copy()
    out["member_key"] = out["member_id"].map(lambda m: _hash_member_key(m, salt))
    return out[["member_key", "plan", "enroll_start", "enroll_end"]]


def build_silver_diagnoses(
    diagnoses: pd.DataFrame, members: pd.DataFrame
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Clean diagnoses: quarantine every row that fails a rule, with its reason.

    Rules: member must exist; service date must not be in the future
    (after 2026-11-29); HCC code must be known; diag_id must be unique;
    service date must fall inside the member's enrollment window.
    """
    known = set(members["member_id"])
    enroll = members.set_index("member_id")
    seen: set[str] = set()
    good, bad = [], []
    for row in diagnoses.to_dict("records"):
        reason = None
        if row["member_id"] not in known:
            reason = "unknown_member"
        elif pd.Timestamp(row["service_date"]) > pd.Timestamp("2026-11-29"):
            reason = "future_service_date"
        elif row["hcc_code"] not in HCC_WEIGHTS:
            reason = "invalid_hcc_code"
        elif row["diag_id"] in seen:
            reason = "duplicate_diag_id"
        elif pd.Timestamp(row["service_date"]) > enroll.loc[
            row["member_id"], "enroll_end"
        ]:
            reason = "after_disenrollment"
        elif pd.Timestamp(row["service_date"]) < enroll.loc[
            row["member_id"], "enroll_start"
        ]:
            reason = "before_enrollment"
        seen.add(str(row["diag_id"]))
        if reason is None:
            good.append(row)
        else:
            bad.append({**row, "quarantine_reason": reason})
    silver = pd.DataFrame(good)
    if not silver.empty:
        silver["member_key"] = silver["member_id"].map(_hash_member_key)
        silver = silver[
            ["diag_id", "member_key", "hcc_code", "service_date", "source_system"]
        ]
    return silver, pd.DataFrame(bad)


def build_member_dim_scd2(members: pd.DataFrame) -> pd.DataFrame:
    """Type 2 member dimension: a plan change closes one row, opens another."""
    rows = []
    for _, m in members.iterrows():
        key = _hash_member_key(str(m["member_id"]))
        if pd.isna(m["plan_change_date"]):
            rows.append(
                {
                    "member_key": key,
                    "plan": m["plan"],
                    "valid_from": m["enroll_start"],
                    "valid_to": m["enroll_end"],
                    "is_current": True,
                }
            )
        else:
            rows.append(
                {
                    "member_key": key,
                    "plan": m["plan"],
                    "valid_from": m["enroll_start"],
                    "valid_to": pd.Timestamp(m["plan_change_date"])
                    - pd.Timedelta(days=1),
                    "is_current": False,
                }
            )
            rows.append(
                {
                    "member_key": key,
                    "plan": str(m["plan_after_change"]),
                    "valid_from": pd.Timestamp(m["plan_change_date"]),
                    "valid_to": m["enroll_end"],
                    "is_current": True,
                }
            )
    return pd.DataFrame(rows)


def _plan_as_of(dim: pd.DataFrame, member_key: str, as_of: pd.Timestamp) -> str | None:
    rows = dim[
        (dim["member_key"] == member_key)
        & (dim["valid_from"] <= as_of)
        & (dim["valid_to"] >= as_of)
    ]
    if rows.empty:
        return None
    return str(rows.iloc[0]["plan"])


def score_as_of(
    silver_diag: pd.DataFrame,
    dim: pd.DataFrame,
    members: pd.DataFrame,
    as_of: pd.Timestamp,
    lookback_months: int = LOOKBACK_MONTHS,
) -> pd.DataFrame:
    """Gold risk scores as of a date: enrolled members, 12-month lookback.

    score = 0.500 base + sum of illustrative HCC weights for diagnoses
    with service_date in [as_of - 12 months, as_of]. Members with no
    diagnosis in the window still score the 0.500 base.
    """
    as_of = pd.Timestamp(as_of)
    window_start = as_of - pd.DateOffset(months=lookback_months)
    enrolled = members[
        (members["enroll_start"] <= as_of) & (members["enroll_end"] >= as_of)
    ].copy()
    enrolled["member_key"] = enrolled["member_id"].map(_hash_member_key)
    in_window = silver_diag[
        (silver_diag["service_date"] >= window_start)
        & (silver_diag["service_date"] <= as_of)
    ].copy()
    in_window["weight"] = in_window["hcc_code"].map(HCC_WEIGHTS)
    agg = (
        in_window.groupby("member_key")
        .agg(diagnosis_count=("diag_id", "count"), weight_sum=("weight", "sum"))
        .reset_index()
    )
    scores = enrolled[["member_key"]].merge(agg, on="member_key", how="left")
    scores["diagnosis_count"] = scores["diagnosis_count"].fillna(0).astype(int)
    scores["weight_sum"] = scores["weight_sum"].fillna(0.0)
    scores["risk_score"] = (BASE_SCORE + scores["weight_sum"]).round(3)
    scores["plan"] = scores["member_key"].map(
        lambda k: _plan_as_of(dim, k, as_of)
    )
    scores["as_of"] = as_of
    return scores[
        ["member_key", "plan", "as_of", "diagnosis_count", "risk_score"]
    ].sort_values("member_key").reset_index(drop=True)


def reconcile_scores(
    scores: pd.DataFrame,
    silver_diag: pd.DataFrame,
    members: pd.DataFrame,
    as_of: pd.Timestamp,
    lookback_months: int = LOOKBACK_MONTHS,
) -> dict:
    """Gold must tie back to silver: diagnoses used == diagnoses in window."""
    as_of = pd.Timestamp(as_of)
    window_start = as_of - pd.DateOffset(months=lookback_months)
    enrolled_keys = set(
        members[
            (members["enroll_start"] <= as_of) & (members["enroll_end"] >= as_of)
        ]["member_id"].map(_hash_member_key)
    )
    in_window = silver_diag[
        (silver_diag["service_date"] >= window_start)
        & (silver_diag["service_date"] <= as_of)
        & (silver_diag["member_key"].isin(enrolled_keys))
    ]
    expected_weight = in_window["hcc_code"].map(HCC_WEIGHTS).sum()
    scored_weight = float(
        (scores["risk_score"] - BASE_SCORE).sum()
    )
    return {
        "diagnoses_in_window": int(len(in_window)),
        "diagnoses_scored": int(scores["diagnosis_count"].sum()),
        "difference": int(len(in_window) - scores["diagnosis_count"].sum()),
        "expected_weight_sum": round(float(expected_weight), 3),
        "scored_weight_sum": round(scored_weight, 3),
        "weight_difference": round(float(expected_weight) - scored_weight, 3),
    }


def scores_payload(scores: pd.DataFrame, as_of: pd.Timestamp) -> dict:
    """JSON body a REST read API would return for the scores (shape only)."""
    return {
        "as_of": pd.Timestamp(as_of).strftime("%Y-%m-%d"),
        "count": int(len(scores)),
        "scores": [
            {
                "member_key": r["member_key"],
                "plan": r["plan"],
                "diagnosis_count": int(r["diagnosis_count"]),
                "risk_score": float(r["risk_score"]),
            }
            for r in scores.to_dict("records")
        ],
    }


def run_risk_adjustment(
    as_of: pd.Timestamp = AS_OF, pit_date: pd.Timestamp = PIT_DATE
) -> dict:
    """End-to-end run: bronze -> de-identified silver -> SCD2 dim -> gold scores.

    Scores as of ``as_of`` and again as of ``pit_date`` (point-in-time
    history), reconciles both, and writes one audit entry per score run.
    """
    members = generate_members()
    diagnoses = generate_diagnoses(members)
    silver_diag, quarantine = build_silver_diagnoses(diagnoses, members)
    dim = build_member_dim_scd2(members)
    scores = score_as_of(silver_diag, dim, members, as_of)
    pit_scores = score_as_of(silver_diag, dim, members, pit_date)
    rec = reconcile_scores(scores, silver_diag, members, as_of)
    pit_rec = reconcile_scores(pit_scores, silver_diag, members, pit_date)
    audit = [
        {
            "run_id": "RA-2026-11-29",
            "as_of": str(pd.Timestamp(as_of).date()),
            "members_scored": int(len(scores)),
            "diagnoses_used": rec["diagnoses_scored"],
            "total_risk_score": round(float(scores["risk_score"].sum()), 3),
        },
        {
            "run_id": "RA-2026-06-30",
            "as_of": str(pd.Timestamp(pit_date).date()),
            "members_scored": int(len(pit_scores)),
            "diagnoses_used": pit_rec["diagnoses_scored"],
            "total_risk_score": round(float(pit_scores["risk_score"].sum()), 3),
        },
    ]
    return {
        "members": int(len(members)),
        "bronze_diagnoses": int(len(diagnoses)),
        "silver_diagnoses": int(len(silver_diag)),
        "quarantined": int(len(quarantine)),
        "quarantine_reasons": quarantine["quarantine_reason"].value_counts().to_dict()
        if not quarantine.empty
        else {},
        "dim_rows": int(len(dim)),
        "scores": scores,
        "pit_scores": pit_scores,
        "reconciliation": rec,
        "pit_reconciliation": pit_rec,
        "audit": audit,
        "payload": scores_payload(scores, as_of),
    }
