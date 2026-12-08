"""Model zoo for loss-cost prediction.

Every model shares one interface — ``fit(X, y)`` / ``predict(X)`` /
``name`` — so the GLM baseline, the tree challengers, the clustering
segments and the neural network can be compared on the same footing:

- ``GLMLossCost`` — Tweedie GLM (power 1.5, log link), the pricing
  workhorse for loss cost; ``GLMFrequency`` / ``GLMSeverity`` split the
  frequency/severity view (Poisson and Gamma GLMs).
- ``RandomForestLossCost`` — random forest regressor.
- ``GradientBoostingLossCost`` — histogram gradient boosting (the
  sklearn implementation of the gradient-boosted-trees family that
  LightGBM belongs to; a LightGBM run is the production swap-in).
- ``NeuralNetLossCost`` — small MLP regressor on scaled features.
- ``RiskSegments`` — k-means clustering over the rating factors; each
  segment reports its observed loss cost so underwriters can see which
  cohorts drive the book.

Predictions are clipped at zero: a loss cost can never be negative.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.cluster import KMeans
from sklearn.ensemble import HistGradientBoostingRegressor, RandomForestRegressor
from sklearn.linear_model import GammaRegressor, PoissonRegressor, TweedieRegressor
from sklearn.neural_network import MLPRegressor
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler


def _clip_non_negative(values: np.ndarray) -> np.ndarray:
    return np.clip(np.asarray(values, dtype=float), 0.0, None)


class BaseModel:
    name = "base"

    def fit(self, X, y):  # pragma: no cover - interface
        raise NotImplementedError

    def predict(self, X):  # pragma: no cover - interface
        raise NotImplementedError


class GLMLossCost(BaseModel):
    """Tweedie GLM for loss cost (power 1.5 sits between Poisson and Gamma)."""

    name = "tweedie-glm"

    def __init__(self, power: float = 1.5, alpha: float = 0.1):
        # Features are scaled first: raw rating factors span very different
        # ranges (mileage in the thousands, dummies in {0, 1}) and the
        # LBFGS solver behind the GLM needs comparable scales to converge.
        self.model = make_pipeline(StandardScaler(), TweedieRegressor(power=power, alpha=alpha, max_iter=1000))

    def fit(self, X, y):
        self.model.fit(X, y)
        return self

    def predict(self, X):
        return _clip_non_negative(self.model.predict(X))


class GLMFrequency(BaseModel):
    """Poisson GLM for claim frequency per unit of exposure."""

    name = "poisson-frequency-glm"

    def __init__(self, alpha: float = 0.1):
        self.model = make_pipeline(StandardScaler(), PoissonRegressor(alpha=alpha, max_iter=1000))

    def fit(self, X, y, exposure=None):
        # y is claim count; exposure weights each row by its time at risk.
        # The scaler step takes no sample weight, so it is routed to the
        # Poisson step by name.
        self.model.fit(X, y, poissonregressor__sample_weight=exposure)
        return self

    def predict(self, X):
        return _clip_non_negative(self.model.predict(X))


class GLMSeverity(BaseModel):
    """Gamma GLM for average claim severity (fit on policies with claims)."""

    name = "gamma-severity-glm"

    def __init__(self, alpha: float = 0.1):
        self.model = make_pipeline(StandardScaler(), GammaRegressor(alpha=alpha, max_iter=1000))

    def fit(self, X, y):
        self.model.fit(X, y)
        return self

    def predict(self, X):
        return _clip_non_negative(self.model.predict(X))


class RandomForestLossCost(BaseModel):
    name = "random-forest"

    def __init__(self, n_estimators: int = 150, random_state: int = 42):
        self.model = RandomForestRegressor(
            n_estimators=n_estimators, random_state=random_state, n_jobs=-1
        )

    def fit(self, X, y):
        self.model.fit(X, y)
        return self

    def predict(self, X):
        return _clip_non_negative(self.model.predict(X))


class GradientBoostingLossCost(BaseModel):
    name = "hist-gradient-boosting"

    def __init__(self, random_state: int = 42):
        self.model = HistGradientBoostingRegressor(random_state=random_state)

    def fit(self, X, y):
        self.model.fit(X, y)
        return self

    def predict(self, X):
        return _clip_non_negative(self.model.predict(X))


class NeuralNetLossCost(BaseModel):
    name = "mlp-neural-net"

    def __init__(self, random_state: int = 42):
        self.model = make_pipeline(
            StandardScaler(),
            MLPRegressor(hidden_layer_sizes=(32, 16), max_iter=500, random_state=random_state),
        )

    def fit(self, X, y):
        self.model.fit(X, y)
        return self

    def predict(self, X):
        return _clip_non_negative(self.model.predict(X))


class RiskSegments:
    """K-means risk segments over the numeric rating features.

    ``fit`` returns the per-segment observed loss cost table; ``predict``
    assigns new policies to segments. Segments are a descriptive tool
    for underwriters, not a pricing model on their own.
    """

    def __init__(self, n_clusters: int = 4, random_state: int = 42):
        self.n_clusters = n_clusters
        self.model = make_pipeline(StandardScaler(), KMeans(n_clusters=n_clusters, n_init=10, random_state=random_state))
        self.segment_table_: pd.DataFrame | None = None

    def fit(self, X: pd.DataFrame, y: pd.Series) -> "RiskSegments":
        numeric = X.select_dtypes(include=[np.number])
        self.model.fit(numeric)
        labels = self.model.predict(numeric)
        table = pd.DataFrame({"segment": labels, "loss_cost": np.asarray(y, dtype=float)})
        summary = table.groupby("segment")["loss_cost"].agg(["mean", "count"]).reset_index()
        summary = summary.rename(columns={"mean": "avg_loss_cost", "count": "policies"})
        self.segment_table_ = summary.sort_values("avg_loss_cost").reset_index(drop=True)
        return self

    def predict(self, X: pd.DataFrame) -> np.ndarray:
        numeric = X.select_dtypes(include=[np.number])
        return np.asarray(self.model.predict(numeric))


def loss_cost_models() -> list[BaseModel]:
    """The challenger set compared in every pipeline run."""
    return [
        GLMLossCost(),
        RandomForestLossCost(),
        GradientBoostingLossCost(),
        NeuralNetLossCost(),
    ]
