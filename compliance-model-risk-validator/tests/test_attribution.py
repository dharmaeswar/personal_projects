"""Tests for sensitivity and attribution analysis (attribution.py)."""

import numpy as np
import pytest
from sklearn.model_selection import train_test_split

from compliance_model_risk import generate_alert_book, train_champion
from compliance_model_risk.attribution import (
    attribution_table,
    key_driver,
    permutation_importance,
    sensitivity_bump,
)
from compliance_model_risk.data import FEATURES


@pytest.fixture(scope="module")
def split():
    book = generate_alert_book(n=4000, seed=42)
    return train_test_split(book, test_size=0.3, random_state=42, stratify=book["sar_worthy"])


@pytest.fixture(scope="module")
def champion(split):
    return train_champion(split[0])


def test_attribution_covers_all_features(split, champion):
    _, test = split
    rows = attribution_table(champion, test, test["sar_worthy"].to_numpy())
    assert len(rows) == len(FEATURES)
    assert {r["feature"] for r in rows} == set(FEATURES)
    assert rows == sorted(rows, key=lambda r: r["auc_drop"], reverse=True)


def test_permutation_importance_is_deterministic(split, champion):
    _, test = split
    y = test["sar_worthy"].to_numpy()
    a = permutation_importance(champion, test, y)
    b = permutation_importance(champion, test, y)
    assert a == b


def test_permutation_drops_are_small_or_positive(split, champion):
    _, test = split
    rows = permutation_importance(champion, test, test["sar_worthy"].to_numpy())
    # Shuffling a real driver must cost AUC; noise can only add a little back.
    assert all(r["auc_drop"] >= -0.01 for r in rows)
    assert sum(r["auc_drop"] for r in rows) > 0.05


def test_velocity_is_key_driver(split, champion):
    _, test = split
    rows = attribution_table(champion, test, test["sar_worthy"].to_numpy())
    # velocity_7d carries the largest variance-weighted latent contribution
    # (coefficient 0.35 on a Poisson(4) count, std ~2), so it drives the
    # champion's score more than structuring_proximity, whose 1.4
    # coefficient sits on a narrow 0-1 feature (std ~0.2).
    assert key_driver(rows) == "velocity_7d"
    assert rows[0]["feature"] == "velocity_7d"


def test_sensitivity_bump_raises_scores(split, champion):
    _, test = split
    bump = sensitivity_bump(champion, test, "structuring_proximity")
    assert bump["mean_score_change"] > 0
    assert bump["rows_affected"] == len(test)
    assert bump["shift"] > 0


def test_binary_bump_flips_only_zero_rows(split, champion):
    _, test = split
    bump = sensitivity_bump(champion, test, "cross_border")
    assert bump["rows_affected"] == int((test["cross_border"] == 0).sum())
    assert bump["shift"] == 1.0
    assert bump["mean_score_change"] > 0


def test_key_driver_matches_top_row(split, champion):
    _, test = split
    rows = attribution_table(champion, test, test["sar_worthy"].to_numpy())
    assert key_driver(rows) == rows[0]["feature"]
    assert key_driver([]) is None
