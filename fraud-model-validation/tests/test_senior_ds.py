from fraud_validation.senior_ds import (
    ModelCard, champion_challenger, evaluate_gates, review_packet, sample_cards,
)


def card(**kw):
    base = dict(name="m", owner="ds", train_window="2026-11", auc=0.78,
                calibration_error=0.03, drift_psi=0.05, data_quality_pass=True)
    base.update(kw)
    return ModelCard(**base)


def test_all_gates_pass():
    assert evaluate_gates(card())["promote"] is True


def test_low_auc_blocks():
    v = evaluate_gates(card(auc=0.65))
    assert v["promote"] is False and "auc" in v["failed"]


def test_drift_blocks_despite_auc():
    v = evaluate_gates(card(auc=0.90, drift_psi=0.25))
    assert v["failed"] == ["drift"]


def test_data_quality_blocks():
    assert "data_quality" in evaluate_gates(card(data_quality_pass=False))["failed"]


def test_challenger_promoted_on_real_gain():
    champ, chall = sample_cards()
    out = champion_challenger(champ, chall)
    assert out["promote_challenger"] is True and out["auc_gain"] == 0.017


def test_challenger_not_promoted_on_tiny_gain():
    out = champion_challenger(card(auc=0.780), card(auc=0.782))
    assert out["promote_challenger"] is False


def test_review_packet_plain_language():
    lines = review_packet(card())
    assert any("ready for stakeholder review" in ln for ln in lines)
    blocked = review_packet(card(drift_psi=0.3))
    assert any("Blocked gates: drift" in ln for ln in blocked)
