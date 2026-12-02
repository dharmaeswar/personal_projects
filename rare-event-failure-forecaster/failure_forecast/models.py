"""Short- and long-horizon failure classifiers.

Two models per horizon, both from scikit-learn: a regularised logistic
regression baseline (class-weighted, so the rare failure class is not
ignored) and a gradient-boosting classifier, which is the stronger model
on this kind of tabular windowed data. No deep-learning framework is used:
the custom architecture here is the windowed feature design plus the
survival model in survival.py, both built from first principles.
"""

from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler


def train_failure_models(X_train, y_train, seed=7):
    """Fit the baseline and the boosted model; return them in a dict."""
    logreg = make_pipeline(
        StandardScaler(),
        LogisticRegression(class_weight="balanced", max_iter=1000, random_state=seed),
    )
    logreg.fit(X_train, y_train)
    boost = HistGradientBoostingClassifier(
        max_iter=200, learning_rate=0.06, max_leaf_nodes=31, random_state=seed
    )
    boost.fit(X_train, y_train)
    return {"logistic": logreg, "boosted": boost}


def predict_proba(models, X):
    """Predicted failure probability per model, as a dict of arrays."""
    return {name: model.predict_proba(X)[:, 1] for name, model in models.items()}
