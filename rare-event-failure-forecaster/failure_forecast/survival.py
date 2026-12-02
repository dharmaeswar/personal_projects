"""Survival analysis from first principles (NumPy only).

- Kaplan-Meier survival curve and Nelson-Aalen cumulative hazard, the
  non-parametric baselines for time-to-failure.
- A Cox proportional-hazards model fit by gradient descent on the Breslow
  partial likelihood, written from scratch: log hazard ratios, risk sets,
  and the concordance index used to judge it. No survival library is used.

Durations are in hours; event = 1 when the unit failed at that duration,
0 when the observation was censored (unit still running at the end).
"""

import numpy as np


def kaplan_meier(durations, events):
    """Return (times, survival) for the Kaplan-Meier estimator."""
    durations = np.asarray(durations, dtype=float)
    events = np.asarray(events, dtype=int)
    times = np.sort(np.unique(durations[events == 1]))
    survival = np.ones(len(times))
    at_risk = len(durations)
    surv = 1.0
    for i, t in enumerate(times):
        at_risk = int((durations >= t).sum())
        died = int(((durations == t) & (events == 1)).sum())
        surv *= (1.0 - died / at_risk) if at_risk else 1.0
        survival[i] = surv
    return times, survival


def nelson_aalen(durations, events):
    """Return (times, cumulative_hazard) for the Nelson-Aalen estimator."""
    durations = np.asarray(durations, dtype=float)
    events = np.asarray(events, dtype=int)
    times = np.sort(np.unique(durations[events == 1]))
    hazard = np.zeros(len(times))
    cum = 0.0
    for i, t in enumerate(times):
        at_risk = int((durations >= t).sum())
        died = int(((durations == t) & (events == 1)).sum())
        cum += died / at_risk if at_risk else 0.0
        hazard[i] = cum
    return times, hazard


def concordance_index(durations, events, risk_scores):
    """Harrell's C-index: share of comparable pairs the risk score orders right."""
    durations = np.asarray(durations, dtype=float)
    events = np.asarray(events, dtype=int)
    risk_scores = np.asarray(risk_scores, dtype=float)
    comparable = concordant = tied = 0
    n = len(durations)
    for i in range(n):
        for j in range(n):
            if durations[i] < durations[j] and events[i] == 1:
                comparable += 1
                if risk_scores[i] > risk_scores[j]:
                    concordant += 1
                elif risk_scores[i] == risk_scores[j]:
                    tied += 1
    if comparable == 0:
        return float("nan")
    return (concordant + 0.5 * tied) / comparable


class CoxProportionalHazards:
    """Cox model fit by gradient descent on the Breslow partial likelihood.

    The fitted coefficients are log hazard ratios: a positive coefficient
    means the feature raises the instantaneous failure hazard.
    """

    def __init__(self, learning_rate=0.05, epochs=300, l2=0.01):
        self.learning_rate = learning_rate
        self.epochs = epochs
        self.l2 = l2
        self.coef_ = None
        self.feature_mean_ = None
        self.feature_scale_ = None

    def fit(self, X, durations, events):
        X = np.asarray(X, dtype=float)
        durations = np.asarray(durations, dtype=float)
        events = np.asarray(events, dtype=int)
        self.feature_mean_ = X.mean(axis=0)
        self.feature_scale_ = X.std(axis=0) + 1e-8
        Xs = (X - self.feature_mean_) / self.feature_scale_
        beta = np.zeros(X.shape[1])
        order = np.argsort(durations)
        Xs, durations, events = Xs[order], durations[order], events[order]
        for _ in range(self.epochs):
            scores = Xs @ beta
            grad = np.zeros_like(beta)
            for i in np.where(events == 1)[0]:
                risk_set = Xs[durations >= durations[i]]
                weights = np.exp(risk_set @ beta)
                weights = weights / weights.sum()
                grad += Xs[i] - weights @ risk_set
            grad = -grad / max(int(events.sum()), 1) + self.l2 * beta
            beta -= self.learning_rate * grad
        self.coef_ = beta
        return self

    def risk_scores(self, X):
        X = np.asarray(X, dtype=float)
        Xs = (X - self.feature_mean_) / self.feature_scale_
        return Xs @ self.coef_

    def hazard_ratios(self, feature_names):
        return dict(zip(feature_names, np.exp(self.coef_).round(3)))
