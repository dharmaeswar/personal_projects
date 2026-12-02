"""Tests for knowledge distillation (soft targets + hard labels)."""

import math

import pytest

from inference_optimizer.distillation import (
    cross_entropy,
    kd_loss,
    kl_divergence,
    make_synthetic_dataset,
    softmax,
    teacher_agreement,
    train_student,
)


def test_softmax_sums_to_one():
    assert sum(softmax([2.0, 1.0, 0.1])) == pytest.approx(1.0)


def test_temperature_softens_distribution():
    logits = [3.0, 0.0, 0.0]
    cold = softmax(logits, temperature=1.0)
    hot = softmax(logits, temperature=4.0)
    assert cold[0] > hot[0]  # hot spreads mass to the runner-ups
    assert hot[1] > cold[1]


def test_temperature_must_be_positive():
    with pytest.raises(ValueError):
        softmax([1.0, 2.0], temperature=0.0)


def test_kl_identical_distributions_is_zero():
    p = [0.5, 0.3, 0.2]
    assert kl_divergence(p, p) == pytest.approx(0.0)


def test_kl_is_nonnegative():
    assert kl_divergence([0.7, 0.3], [0.5, 0.5]) > 0


def test_kl_zero_probability_terms_skipped():
    assert kl_divergence([1.0, 0.0], [0.9, 0.1]) == pytest.approx(
        math.log(1.0 / 0.9))


def test_cross_entropy_confident_correct_is_small():
    assert cross_entropy([0.9, 0.05, 0.05], 0) == pytest.approx(
        -math.log(0.9))


def test_cross_entropy_label_out_of_range():
    with pytest.raises(ValueError):
        cross_entropy([0.5, 0.5], 2)


def test_kd_loss_alpha_zero_is_pure_hard_loss():
    loss, _, hard = kd_loss([2.0, 0.5], [1.0, 1.0], 0,
                            temperature=4.0, alpha=0.0)
    assert loss == pytest.approx(hard)


def test_kd_loss_alpha_one_is_pure_soft_loss():
    loss, soft, _ = kd_loss([2.0, 0.5], [1.0, 1.0], 0,
                            temperature=4.0, alpha=1.0)
    assert loss == pytest.approx(16.0 * soft)


def test_kd_loss_identical_logits_soft_part_is_zero():
    _, soft, _ = kd_loss([2.0, 0.5, -1.0], [2.0, 0.5, -1.0], 0,
                         temperature=4.0, alpha=0.7)
    assert soft == pytest.approx(0.0)


def test_kd_loss_alpha_bounds_checked():
    with pytest.raises(ValueError):
        kd_loss([1.0, 0.0], [1.0, 0.0], 0, alpha=1.5)


def test_training_reduces_loss_and_raises_agreement():
    dataset = make_synthetic_dataset(40, 4, 3, seed=7)
    weights, history = train_student(dataset, 4, 3, temperature=4.0,
                                     alpha=0.7, learning_rate=0.5,
                                     epochs=200, seed=7)
    first_loss = history[0][1]
    last_loss = history[-1][1]
    first_agree = history[0][2]
    last_agree = history[-1][2]
    assert last_loss < first_loss
    assert last_agree >= first_agree
    assert last_agree > 0.8
    assert teacher_agreement(weights, dataset) == pytest.approx(last_agree)


def test_training_is_deterministic():
    dataset = make_synthetic_dataset(20, 3, 2, seed=11)
    w1, h1 = train_student(dataset, 3, 2, epochs=40, seed=3)
    w2, h2 = train_student(dataset, 3, 2, epochs=40, seed=3)
    assert w1 == w2
    assert h1 == h2


def test_empty_dataset_rejected():
    with pytest.raises(ValueError):
        train_student([], 3, 2)
