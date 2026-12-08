"""Tests for the R&D rating-factor research module (GEICO R&D Analyst)."""

import math

from src import rating_research as rr
from src import seed


def test_research_is_deterministic(data):
    first = rr.research_report(data)
    second = rr.research_report(seed.generate())
    assert first == second


def test_analysis_covers_120_unique_policies(data):
    rows, excluded = rr.build_analysis_rows(data)
    assert len(rows) == 120
    assert len({r["policy_id"] for r in rows}) == 120
    assert excluded["duplicate_policy_rows"] == 2


def test_bad_claims_are_excluded_and_counted(data):
    rows, excluded = rr.build_analysis_rows(data)
    assert excluded["claims_unknown_policy"] == 2
    assert excluded["claims_before_issue"] == 1
    counted = sum(r["claim_count"] for r in rows)
    # 43 claim rows total (40 seeded + 3 planted bad copies); the 3 bad
    # copies are set aside, the 40 originals all count.
    assert counted == 40
    assert sum(r["incurred"] for r in rows) > 0


def test_missing_dob_policies_excluded_from_age_band_only(data):
    rows, excluded = rr.build_analysis_rows(data)
    holders = {h["holder_id"]: h for h in data["holders"]}
    missing = {p["policy_id"] for p in data["policies"]
               if holders.get(p["holder_id"], {}).get("dob") is None}
    # Two holders have no dob; every policy of theirs is age-band-blind.
    assert excluded["policies_missing_dob"] == len(missing)
    table, _ = rr.summarise(rows, "age_band")
    assert sum(s["policies"] for s in table.values()) == 120 - len(missing)
    product_table, _ = rr.summarise(rows, "product")
    assert sum(s["policies"] for s in product_table.values()) == 120


def test_factor_totals_reconcile(data):
    rows, _ = rr.build_analysis_rows(data)
    for factor in ("product", "region", "age_band", "face_band"):
        table, _ = rr.summarise(rows, factor)
        kept = [r for r in rows if r[factor] is not None]
        assert round(sum(s["earned_premium"] for s in table.values()), 2) \
            == round(sum(r["annual_premium"] for r in kept), 2)
        assert round(sum(s["incurred"] for s in table.values()), 2) \
            == round(sum(r["incurred"] for r in kept), 2)
        assert sum(s["policies"] for s in table.values()) == len(kept)


def test_z_test_known_values():
    z, p = rr.frequency_z_test(10, 100, 0.10)
    assert z == 0.0 and p == 1.0
    z, p = rr.frequency_z_test(20, 100, 0.10)
    expected_z = 0.10 / math.sqrt(0.09 / 100)
    assert abs(z - expected_z) < 1e-9
    assert 0.0 < p < 0.001
    z, p = rr.frequency_z_test(0, 0, 0.10)
    assert (z, p) == (0.0, 1.0)


def test_low_credibility_levels_never_significant():
    # "Tiny" has 3 policies, all with a claim: its frequency (1.0) is far
    # above the portfolio average, so z is large — but with 3 policies it
    # is not credible and must never be called significant.
    tiny = [{"product": "Tiny", "region": "West", "age_band": "30-44",
             "face_band": "$500k+", "face_amount": 900000,
             "annual_premium": 9000.0, "claim_count": 1, "incurred": 9000.0}
            for _ in range(3)]
    big = [{"product": "Big", "region": "West", "age_band": "30-44",
            "face_band": "$500k+", "face_amount": 900000,
            "annual_premium": 9000.0, "claim_count": 1, "incurred": 9000.0}
           for _ in range(10)]
    big += [{"product": "Big", "region": "West", "age_band": "30-44",
             "face_band": "$500k+", "face_amount": 900000,
             "annual_premium": 9000.0, "claim_count": 0, "incurred": 0.0}
            for _ in range(90)]
    table, _ = rr.summarise(tiny + big, "product")
    stats = table["Tiny"]
    assert stats["policies"] == 3
    assert stats["credible"] is False
    assert abs(stats["frequency_z"]) >= 1.96
    assert stats["significant"] is False


def test_derived_metrics_are_consistent(data):
    rows, _ = rr.build_analysis_rows(data)
    table, _ = rr.summarise(rows, "product")
    for stats in table.values():
        assert abs(stats["adequacy_index"]
                   - round(stats["loss_ratio"] / 0.65, 3)) < 1e-9
        assert stats["cost_per_1k_face"] >= 0.0
        assert stats["frequency"] == round(
            stats["claims"] / stats["policies"], 4)
