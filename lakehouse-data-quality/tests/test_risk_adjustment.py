"""Tests for the risk-adjustment module (lakehouse.risk_adjustment)."""

import pandas as pd
import pytest

from lakehouse.risk_adjustment import (
    BASE_SCORE,
    HCC_WEIGHTS,
    _hash_member_key,
    build_member_dim_scd2,
    build_silver_diagnoses,
    deidentify_members,
    generate_diagnoses,
    generate_members,
    reconcile_scores,
    run_risk_adjustment,
    score_as_of,
    scores_payload,
)


@pytest.fixture(scope="module")
def built():
    members = generate_members()
    diagnoses = generate_diagnoses(members)
    silver, quarantine = build_silver_diagnoses(diagnoses, members)
    dim = build_member_dim_scd2(members)
    return members, diagnoses, silver, quarantine, dim


def test_members_and_diagnoses_shapes(built):
    members, diagnoses, silver, quarantine, dim = built
    assert len(members) == 40
    assert members["member_id"].is_unique
    # 8 members change plan mid-year -> 48 dim rows (32 single + 8 x 2).
    assert len(dim) == 48
    assert set(dim["member_key"]) == set(members["member_id"].map(_hash_member_key))


def test_deidentify_drops_phi(built):
    members, *_ = built
    silver_members = deidentify_members(members)
    assert "full_name" not in silver_members.columns
    assert "date_of_birth" not in silver_members.columns
    assert "member_id" not in silver_members.columns
    assert "member_key" in silver_members.columns
    assert silver_members["member_key"].is_unique
    # Deterministic: same member, same key.
    assert (
        deidentify_members(members).set_index("member_key").index.tolist()
        == silver_members["member_key"].tolist()
    )
    assert _hash_member_key("M001") != _hash_member_key("M002")
    assert len(_hash_member_key("M001")) == 16


def test_quarantine_counts_and_reasons(built):
    _, diagnoses, silver, quarantine, _ = built
    assert len(quarantine) == 6
    assert len(silver) == len(diagnoses) - 6
    reasons = quarantine["quarantine_reason"].value_counts().to_dict()
    assert reasons == {
        "unknown_member": 2,
        "future_service_date": 1,
        "invalid_hcc_code": 1,
        "duplicate_diag_id": 1,
        "after_disenrollment": 1,
    }
    assert "quarantine_reason" in quarantine.columns
    assert silver["member_key"].notna().all()
    assert set(silver["hcc_code"]) <= set(HCC_WEIGHTS)


def test_scd2_plan_change_rows(built):
    members, _, _, _, dim = built
    changers = members[members["plan_change_date"].notna()]
    assert len(changers) == 8
    for _, m in changers.iterrows():
        key = _hash_member_key(str(m["member_id"]))
        rows = dim[dim["member_key"] == key].sort_values("valid_from")
        assert len(rows) == 2
        assert rows.iloc[0]["plan"] == m["plan"]
        assert rows.iloc[1]["plan"] == m["plan_after_change"]
        assert not rows.iloc[0]["is_current"]
        assert rows.iloc[1]["is_current"]
        # Validity windows are contiguous: old row ends the day before new starts.
        assert rows.iloc[0]["valid_to"] == rows.iloc[1]["valid_from"] - pd.Timedelta(days=1)


def test_scoring_hand_computed():
    members = pd.DataFrame(
        [
            {
                "member_id": "M001",
                "full_name": "Member 1",
                "date_of_birth": pd.Timestamp("1960-01-01"),
                "plan": "MA-PPO",
                "enroll_start": pd.Timestamp("2025-01-01"),
                "enroll_end": pd.Timestamp("2026-12-31"),
                "plan_change_date": pd.NaT,
                "plan_after_change": None,
            }
        ]
    )
    silver = pd.DataFrame(
        [
            {"diag_id": "D1", "member_key": _hash_member_key("M001"),
             "hcc_code": "HCC19", "service_date": pd.Timestamp("2026-05-01"),
             "source_system": "claims"},
            {"diag_id": "D2", "member_key": _hash_member_key("M001"),
             "hcc_code": "HCC85", "service_date": pd.Timestamp("2026-10-01"),
             "source_system": "encounter"},
            # Outside the 12-month lookback for 2026-11-29: must not count.
            {"diag_id": "D3", "member_key": _hash_member_key("M001"),
             "hcc_code": "HCC8", "service_date": pd.Timestamp("2025-06-01"),
             "source_system": "claims"},
        ]
    )
    dim = build_member_dim_scd2(members)
    scores = score_as_of(silver, dim, members, pd.Timestamp("2026-11-29"))
    assert len(scores) == 1
    row = scores.iloc[0]
    assert row["diagnosis_count"] == 2
    assert row["risk_score"] == pytest.approx(
        BASE_SCORE + HCC_WEIGHTS["HCC19"] + HCC_WEIGHTS["HCC85"]
    )
    assert row["plan"] == "MA-PPO"


def test_disenrolled_member_not_scored(built):
    members, _, silver, _, dim = built
    scores = score_as_of(silver, dim, members, pd.Timestamp("2026-11-29"))
    disenrolled = members[members["enroll_end"] < pd.Timestamp("2026-11-29")]
    assert len(disenrolled) == 6
    assert len(scores) == 34
    scored_keys = set(scores["member_key"])
    for mid in disenrolled["member_id"]:
        assert _hash_member_key(mid) not in scored_keys


def test_point_in_time_scores_differ(built):
    members, _, silver, _, dim = built
    now = score_as_of(silver, dim, members, pd.Timestamp("2026-11-29"))
    pit = score_as_of(silver, dim, members, pd.Timestamp("2026-06-30"))
    # As of 2026-06-30 all 40 members are enrolled; as of 2026-11-29 only 34.
    assert len(pit) == 40
    assert len(now) == 34
    assert pit["risk_score"].sum() != now["risk_score"].sum()


def test_reconciliation_is_exact(built):
    members, _, silver, _, dim = built
    for as_of in (pd.Timestamp("2026-11-29"), pd.Timestamp("2026-06-30")):
        scores = score_as_of(silver, dim, members, as_of)
        rec = reconcile_scores(scores, silver, members, as_of)
        assert rec["difference"] == 0
        assert rec["weight_difference"] == 0.0
        assert rec["diagnoses_in_window"] == rec["diagnoses_scored"]


def test_run_summary_counts():
    summary = run_risk_adjustment()
    assert summary["members"] == 40
    assert summary["quarantined"] == 6
    assert summary["dim_rows"] == 48
    assert summary["reconciliation"]["difference"] == 0
    assert summary["pit_reconciliation"]["difference"] == 0
    assert len(summary["audit"]) == 2
    assert summary["audit"][0]["members_scored"] == 34
    assert summary["audit"][1]["members_scored"] == 40
    assert summary["audit"][0]["run_id"] == "RA-2026-11-29"
    assert summary["audit"][1]["run_id"] == "RA-2026-06-30"


def test_scores_payload_shape():
    summary = run_risk_adjustment()
    payload = summary["payload"]
    assert payload["as_of"] == "2026-11-29"
    assert payload["count"] == len(summary["scores"])
    assert set(payload["scores"][0]) == {
        "member_key", "plan", "diagnosis_count", "risk_score",
    }
    assert all("M0" not in s["member_key"] for s in payload["scores"])
