import numpy as np
import pytest
from sklearn.model_selection import train_test_split

from compliance_model_risk import (
    generate_alert_book,
    train_champion,
)
from compliance_model_risk.alert_model import predict_scores
from compliance_model_risk.limitation_impact import (
    coefficient_standard_errors,
    limitation_impact,
    perturbed_scores,
    scenario_table,
    shift_feature,
)
from compliance_model_risk.report import build_report


@pytest.fixture(scope="module")
def split():
    book = generate_alert_book(n=4000, seed=42)
    train, test = train_test_split(
        book, test_size=0.3, random_state=42, stratify=book["sar_worthy"]
    )
    return train, test


@pytest.fixture(scope="module")
def champion(split):
    return train_champion(split[0])


# --- standard errors ---

def test_standard_errors_positive_finite(split, champion):
    se_intercept, se_coefs = coefficient_standard_errors(champion, split[0])
    assert np.isfinite(se_intercept) and se_intercept > 0
    assert len(se_coefs) == 6
    assert np.all(np.isfinite(se_coefs)) and np.all(se_coefs > 0)


def test_standard_errors_shrink_with_more_data(split, champion):
    big = generate_alert_book(n=12000, seed=42)
    big_train, _ = train_test_split(
        big, test_size=0.3, random_state=42, stratify=big["sar_worthy"]
    )
    big_champion = train_champion(big_train)
    _, se_small = coefficient_standard_errors(champion, split[0])
    _, se_big = coefficient_standard_errors(big_champion, big_train)
    assert np.mean(se_big) < np.mean(se_small)


# --- perturbed scores ---

def test_perturbed_scores_shape(split, champion):
    scores = perturbed_scores(champion, split[1], n_draws=50, seed=7, train=split[0])
    assert scores.shape == (50, len(split[1]))
    assert np.all((scores >= 0) & (scores <= 1))


def test_perturbed_scores_reproducible(split, champion):
    a = perturbed_scores(champion, split[1], n_draws=20, seed=7, train=split[0])
    b = perturbed_scores(champion, split[1], n_draws=20, seed=7, train=split[0])
    assert np.allclose(a, b)


def test_perturbed_scores_centred_on_base(split, champion):
    base = predict_scores(champion, split[1])
    stressed = perturbed_scores(champion, split[1], n_draws=200, seed=7, train=split[0])
    assert abs(stressed.mean(axis=0).mean() - base.mean()) < 0.02


def test_perturbed_scores_fall_back_without_train(split, champion):
    scores = perturbed_scores(champion, split[1], n_draws=10, seed=7)
    assert scores.shape == (10, len(split[1]))
    assert np.all((scores >= 0) & (scores <= 1))


# --- limitation impact ---

def test_limitation_impact_keys_and_bounds(split, champion):
    y = split[1]["sar_worthy"].to_numpy()
    base = predict_scores(champion, split[1])
    stressed = perturbed_scores(champion, split[1], n_draws=50, seed=7, train=split[0])
    out = limitation_impact(y, base, stressed)
    assert out["n_draws"] == 50
    assert 0.0 <= out["worst_recall"] <= out["mean_recall"] <= 1.0
    assert 0.0 <= out["min_roc_auc"] <= out["mean_roc_auc"] <= 1.0
    assert out["delta_recall_worst"] <= out["delta_recall_mean"] + 1e-9
    assert out["max_alerts"] >= out["mean_alerts"]


# --- assumption shifts ---

def test_shift_feature_only_moves_one_column(split):
    frame = split[1]
    shifted = shift_feature(frame, "velocity_7d", 1.0)
    assert (shifted["velocity_7d"] - frame["velocity_7d"] == 1.0).all()
    assert (shifted["amount_log"] == frame["amount_log"]).all()
    assert frame["velocity_7d"].equals(split[1]["velocity_7d"])


def test_shift_feature_unknown_raises(split):
    with pytest.raises(ValueError, match="unknown feature"):
        shift_feature(split[1], "not_a_feature", 1.0)


def test_velocity_shift_changes_scores(split, champion):
    base = predict_scores(champion, split[1])
    shifted = shift_feature(split[1], "velocity_7d", 1.0)
    assert not np.allclose(predict_scores(champion, shifted), base)


# --- scenario table ---

def test_scenario_table_rows(split, champion):
    y = split[1]["sar_worthy"].to_numpy()
    rows = scenario_table(y, champion, split[1], n_draws=50, seed=7, train=split[0])
    assert [r["scenario"] for r in rows] == [
        "baseline",
        "coefficient noise (1 SE, mean of draws)",
        "coefficient noise (1 SE, worst draw)",
        "velocity assumption +1 txn / 7d",
        "amount assumption +0.5 log",
        "structuring assumption +0.2",
    ]
    assert rows[0]["delta_recall"] == 0.0
    for r in rows:
        assert 0.0 <= r["roc_auc"] <= 1.0
        assert 0.0 <= r["recall"] <= 1.0


def test_report_carries_limitation_impact(split, champion):
    from compliance_model_risk import generate_monitoring_book, train_benchmark, train_challenger
    from compliance_model_risk.governance import ModelInventory

    train, test = split
    later = generate_monitoring_book(n=4000, seed=7, drift=0.15)
    report = build_report(
        train, test, later, champion, train_challenger(train),
        train_benchmark(train), ModelInventory(),
    )
    assert "limitation_impact" in report
    assert len(report["limitation_impact"]) == 6
    assert report["limitation_impact"][0]["scenario"] == "baseline"
