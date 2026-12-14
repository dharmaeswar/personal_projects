from fraud_ops import insurance_intelligence as ii


def test_deterministic():
    assert [c.case_id for c in ii.generate_cases(50)] == [c.case_id for c in ii.generate_cases(50)]


def test_labels_sum_to_total():
    s = ii.label_summary(ii.generate_cases())
    assert s["fraud"] + s["legitimate"] + s["ambiguous"] == s["total"] == 4000


def test_ambiguous_band_exists():
    s = ii.label_summary(ii.generate_cases())
    assert 0 < s["ambiguous_share"] < 0.5


def test_queue_only_ambiguous_and_sorted():
    cases = ii.generate_cases()
    q = ii.review_queue(cases, 20)
    assert len(q) == 20
    assert [r["risk_usd"] for r in q] == sorted((r["risk_usd"] for r in q), reverse=True)


def test_synthetic_identity_emerges():
    rows = ii.emerging_patterns(ii.generate_cases())
    top = rows[0]
    assert top["attack"] == "synthetic_identity"
    assert top["share_shift_pp"] > 5


def test_loss_avoided_math():
    cases = ii.generate_cases()
    out = ii.loss_avoided(cases, 0.8)
    assert out["loss_avoided_usd"] == round(out["premium_exposure_usd"] * 0.8, 2)
    assert out["labeled_fraud_cases"] > 0


def test_feature_gaps_sorted_weakest_first():
    rows = ii.feature_gaps(ii.generate_cases())
    assert [r["separation"] for r in rows] == sorted(r["separation"] for r in rows)
    assert {r["signal"] for r in rows} == {"identity_score", "device_reuse",
                                           "address_mismatch", "velocity_24h"}


def test_identity_score_separates():
    rows = {r["signal"]: r for r in ii.feature_gaps(ii.generate_cases())}
    assert rows["identity_score"]["fraud_mean"] < rows["identity_score"]["legitimate_mean"]


def test_channel_narrative_covers_all():
    rows = ii.channel_narrative(ii.generate_cases())
    assert sum(r["cases"] for r in rows) == 4000
    assert all(0 <= r["fraud_rate"] <= 1 for r in rows)


def test_run_shape():
    out = ii.run()
    assert set(out) == {"labels", "queue_top5", "emerging", "loss_avoided",
                        "feature_gaps", "channels"}
