"""Knowledge distillation: train a small student from a large teacher.

A big model is too heavy to serve, so a smaller student is trained to
match it. The student learns from two signals at once: the teacher's soft
probabilities (which carry "dark knowledge" — which wrong answers are
almost right) at a temperature, and the true hard labels. This module is
the training-side half of model compression; pruning (see pruning.py)
is the other half.

Everything is plain Python on small synthetic numbers: a linear student
over fixed feature vectors, trained by gradient descent on the Hinton
distillation loss. No real teacher model, no real training data.
"""

import math
import random


def softmax(logits, temperature=1.0):
    """Softmax with temperature.

    Higher temperature softens the distribution (at T=4 the runner-up
    classes get real probability mass); T=1 is the plain softmax.
    """
    if temperature <= 0:
        raise ValueError("temperature must be positive")
    scaled = [z / temperature for z in logits]
    top = max(scaled)
    exps = [math.exp(z - top) for z in scaled]
    total = sum(exps)
    return [e / total for e in exps]


def kl_divergence(p, q):
    """KL(p || q) between two probability distributions.

    Terms with p == 0 contribute 0. Raises when the lengths differ or
    when q has a zero where p is nonzero (the divergence is infinite).
    """
    if len(p) != len(q):
        raise ValueError("distributions must have the same length")
    total = 0.0
    for pi, qi in zip(p, q):
        if pi == 0:
            continue
        if qi <= 0:
            raise ValueError("q must be positive where p is nonzero")
        total += pi * math.log(pi / qi)
    return total


def cross_entropy(probs, label):
    """Cross-entropy of a predicted distribution against a hard label."""
    if not 0 <= label < len(probs):
        raise ValueError("label out of range")
    if probs[label] <= 0:
        raise ValueError("predicted probability of the true label is zero")
    return -math.log(probs[label])


def kd_loss(teacher_logits, student_logits, label, temperature=4.0, alpha=0.7):
    """Hinton distillation loss for one example.

    ``alpha * T^2 * KL(teacher_T || student_T) + (1 - alpha) * CE(student_1, label)``.
    The T^2 factor keeps the soft-target gradient on the same scale as
    the hard-label gradient when the temperature changes. Returns
    (loss, soft_loss, hard_loss) so a caller can see which signal
    dominates.
    """
    if not 0 <= alpha <= 1:
        raise ValueError("alpha must be between 0 and 1")
    teacher_soft = softmax(teacher_logits, temperature)
    student_soft = softmax(student_logits, temperature)
    student_hard = softmax(student_logits, 1.0)
    soft = kl_divergence(teacher_soft, student_soft)
    hard = cross_entropy(student_hard, label)
    return alpha * temperature * temperature * soft + (1 - alpha) * hard, soft, hard


def _kd_logits_gradient(teacher_logits, student_logits, label,
                        temperature=4.0, alpha=0.7):
    """Gradient of :func:`kd_loss` with respect to the student logits.

    Soft part: ``alpha * T * (q_T - p_T)``; hard part:
    ``(1 - alpha) * (q_1 - onehot)``.
    """
    teacher_soft = softmax(teacher_logits, temperature)
    student_soft = softmax(student_logits, temperature)
    student_hard = softmax(student_logits, 1.0)
    grad = []
    for i in range(len(student_logits)):
        g = alpha * temperature * (student_soft[i] - teacher_soft[i])
        g += (1 - alpha) * (student_hard[i] - (1.0 if i == label else 0.0))
        grad.append(g)
    return grad


def _matvec(matrix, vector):
    """Row-vector times matrix: returns [sum(x_j * W[j][k]) for k]."""
    n_classes = len(matrix[0])
    out = [0.0] * n_classes
    for j, x in enumerate(vector):
        row = matrix[j]
        for k in range(n_classes):
            out[k] += x * row[k]
    return out


def make_synthetic_dataset(n_examples, n_features, n_classes, seed=7):
    """Seeded synthetic distillation data.

    Returns a list of (features, teacher_logits, label). The teacher is a
    fixed random linear map; the label is the teacher's argmax, so the
    teacher is always "right" by construction and the student has a real
    target to chase. No real data anywhere.
    """
    rng = random.Random(seed)
    teacher_w = [[rng.uniform(-1.0, 1.0) for _ in range(n_classes)]
                 for _ in range(n_features)]
    dataset = []
    for _ in range(n_examples):
        features = [rng.uniform(-1.0, 1.0) for _ in range(n_features)]
        logits = _matvec(teacher_w, features)
        dataset.append((features, logits, max(range(n_classes),
                                              key=lambda k: logits[k])))
    return dataset


def teacher_agreement(weights, dataset):
    """Fraction of examples where the student's argmax matches the teacher's."""
    if not dataset:
        raise ValueError("dataset must not be empty")
    matches = 0
    for features, teacher_logits, _ in dataset:
        student_logits = _matvec(weights, features)
        if (max(range(len(student_logits)), key=lambda k: student_logits[k])
                == max(range(len(teacher_logits)),
                       key=lambda k: teacher_logits[k])):
            matches += 1
    return matches / len(dataset)


def train_student(dataset, n_features, n_classes, temperature=4.0,
                  alpha=0.7, learning_rate=0.1, epochs=200, seed=7):
    """Train a linear student on a teacher's soft targets.

    Gradient descent on the mean :func:`kd_loss` over the dataset.
    Returns (weights, history) where history is a list of
    (epoch, mean_loss, teacher_agreement) recorded at epoch 1, every
    20 epochs, and the final epoch, so a caller can see the loss fall
    and the agreement rise. Weights start from a small seeded random init.
    """
    if not dataset:
        raise ValueError("dataset must not be empty")
    if not 0 <= alpha <= 1:
        raise ValueError("alpha must be between 0 and 1")
    if temperature <= 0:
        raise ValueError("temperature must be positive")
    # Init from a different stream than the dataset seed: the teacher's
    # weights come from Random(seed), so Random(seed) here would make
    # the student a scaled copy of the teacher and "learning" a no-op.
    rng = random.Random(seed + 1000)
    weights = [[rng.uniform(-0.1, 0.1) for _ in range(n_classes)]
               for _ in range(n_features)]
    history = []
    for epoch in range(1, epochs + 1):
        grads = [[0.0] * n_classes for _ in range(n_features)]
        total_loss = 0.0
        for features, teacher_logits, label in dataset:
            student_logits = _matvec(weights, features)
            loss, _, _ = kd_loss(teacher_logits, student_logits, label,
                                 temperature, alpha)
            total_loss += loss
            dlogits = _kd_logits_gradient(teacher_logits, student_logits,
                                          label, temperature, alpha)
            for j, x in enumerate(features):
                for k in range(n_classes):
                    grads[j][k] += x * dlogits[k] / len(dataset)
        for j in range(n_features):
            for k in range(n_classes):
                weights[j][k] -= learning_rate * grads[j][k]
        if epoch == 1 or epoch % 20 == 0 or epoch == epochs:
            history.append((epoch, total_loss / len(dataset),
                            teacher_agreement(weights, dataset)))
    return weights, history
