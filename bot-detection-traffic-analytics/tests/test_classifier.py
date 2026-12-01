"""Tests for the from-scratch logistic classifier."""

from botdetect.classifier import LogisticClassifier, calibrate_threshold

# Clearly separable two-feature data: label 1 lives far from label 0.
TRAIN_X = [[0.0, 0.0], [0.1, 0.2], [0.2, 0.0], [0.0, 0.1],
           [5.0, 5.0], [5.1, 4.9], [4.8, 5.2], [5.2, 5.0]]
TRAIN_Y = [0, 0, 0, 0, 1, 1, 1, 1]


def test_probabilities_in_unit_interval():
    model = LogisticClassifier().fit(TRAIN_X, TRAIN_Y)
    probas = model.predict_proba([[0.0, 0.0], [5.0, 5.0], [2.5, 2.5]])
    assert all(0.0 <= p <= 1.0 for p in probas)


def test_separable_data_classified_correctly():
    model = LogisticClassifier().fit(TRAIN_X, TRAIN_Y)
    preds = model.predict(TRAIN_X)
    assert preds == TRAIN_Y


def test_high_score_for_positive_class_region():
    model = LogisticClassifier().fit(TRAIN_X, TRAIN_Y)
    proba = model.predict_proba([[5.0, 5.0]])[0]
    assert proba > 0.9
    assert model.predict_proba([[0.0, 0.0]])[0] < 0.1


def test_calibrate_threshold_maximises_f1():
    probas = [0.1, 0.2, 0.4, 0.6, 0.8, 0.9]
    labels = [0, 0, 0, 1, 1, 1]
    threshold, f1 = calibrate_threshold(probas, labels)
    assert 0.0 < threshold <= 0.6
    assert f1 == 1.0


def test_calibrate_threshold_handles_all_negative():
    threshold, f1 = calibrate_threshold([0.1, 0.2, 0.3], [0, 0, 0])
    assert f1 == 0.0
    assert 0.0 <= threshold <= 1.0
