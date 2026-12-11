"""ML predictive-model research for systematic trading (Two Sigma update).

Walk-forward machine-learning forecasting the way a quantitative
software team supports researchers: point-in-time features, ridge
regression trained only on past data, out-of-sample evaluation with
information coefficient and a hypothesis test, a cost-aware backtest
of the ML signal, and a small model registry / serving stub so a
trained model can be versioned and queried.

All data is synthetic and seeded. No real market data, no claim about
any real fund, strategy, or live return. NumPy / pandas / SciPy only.
"""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field

import numpy as np
import pandas as pd
from scipy import stats


def build_features(prices: pd.Series) -> pd.DataFrame:
    """Point-in-time features known at close of day t (no look-ahead)."""
    ret = prices.pct_change()
    feats = pd.DataFrame(index=prices.index)
    for lag in (1, 5, 21):
        feats[f"ret_{lag}d"] = prices.pct_change(lag)
    feats["vol_21d"] = ret.rolling(21).std()
    feats["ma_ratio"] = prices.rolling(10).mean() / prices.rolling(50).mean() - 1.0
    delta = prices.diff()
    gain = delta.clip(lower=0).rolling(14).mean()
    loss = (-delta.clip(upper=0)).rolling(14).mean()
    feats["rsi"] = 100.0 - 100.0 / (1.0 + gain / loss.replace(0, np.nan))
    feats["zscore_20d"] = (prices - prices.rolling(20).mean()) / prices.rolling(20).std()
    return feats


def _ridge_fit(X: np.ndarray, y: np.ndarray, alpha: float = 1.0):
    """Closed-form ridge with intercept; returns (coef, intercept, mu, sd)."""
    mu, sd = X.mean(axis=0), X.std(axis=0)
    sd = np.where(sd == 0, 1.0, sd)
    Xs = (X - mu) / sd
    y_mean = y.mean()
    coef = np.linalg.solve(Xs.T @ Xs + alpha * np.eye(X.shape[1]), Xs.T @ (y - y_mean))
    return coef, y_mean, mu, sd


@dataclass
class TrainedModel:
    version: str
    feature_names: list
    coef: np.ndarray
    intercept: float
    mu: np.ndarray
    sd: np.ndarray
    metrics: dict = field(default_factory=dict)

    def predict(self, features: pd.DataFrame) -> np.ndarray:
        """Serving stub: score new point-in-time feature rows."""
        X = features[self.feature_names].to_numpy(dtype=float)
        return self.intercept + ((X - self.mu) / self.sd) @ self.coef


class ModelRegistry:
    """In-memory versioned registry: register, fetch latest, list."""

    def __init__(self):
        self._models = {}

    def register(self, model: TrainedModel) -> str:
        self._models[model.version] = model
        return model.version

    def latest(self) -> TrainedModel:
        if not self._models:
            raise KeyError("registry is empty")
        return self._models[sorted(self._models)[-1]]

    def versions(self) -> list:
        return sorted(self._models)


def _fold_predict(args):
    X, y, train_idx, test_idx, alpha = args
    coef, intercept, mu, sd = _ridge_fit(X[train_idx], y[train_idx], alpha)
    preds = intercept + ((X[test_idx] - mu) / sd) @ coef
    return test_idx, preds


def walk_forward_forecast(prices: pd.Series, train_size: int = 252,
                          test_size: int = 63, alpha: float = 1.0,
                          workers: int = 1) -> pd.DataFrame:
    """Expanding-window walk-forward forecasts of next-day return.

    Each fold trains only on data strictly before its test block, so
    every prediction is genuinely out of sample. ``workers > 1``
    evaluates folds concurrently (results are identical either way).
    Returns a frame with ``prediction`` and realised ``next_return``.
    """
    feats = build_features(prices)
    target = prices.pct_change().shift(-1)
    data = feats.join(target.rename("y")).dropna()
    X = data[feats.columns].to_numpy(dtype=float)
    y = data["y"].to_numpy(dtype=float)
    folds, start = [], train_size
    while start < len(data):
        test_idx = np.arange(start, min(start + test_size, len(data)))
        folds.append((X, y, np.arange(0, start), test_idx, alpha))
        start += test_size
    if not folds:
        raise ValueError("not enough data for one walk-forward fold")
    if workers > 1:
        with ThreadPoolExecutor(max_workers=workers) as pool:
            results = list(pool.map(_fold_predict, folds))
    else:
        results = [_fold_predict(f) for f in folds]
    pred = np.full(len(data), np.nan)
    for test_idx, preds in results:
        pred[test_idx] = preds
    out = pd.DataFrame({"prediction": pred, "next_return": y}, index=data.index)
    return out.dropna()


def evaluate_forecast(forecast: pd.DataFrame) -> dict:
    """Information coefficient, its t-stat / p-value, and hit rate."""
    pred, realised = forecast["prediction"], forecast["next_return"]
    ic = float(np.corrcoef(pred, realised)[0, 1])
    n = len(forecast)
    t_stat = ic * np.sqrt(max(n - 2, 1)) / np.sqrt(max(1 - ic ** 2, 1e-12))
    return {
        "n": n,
        "ic": ic,
        "ic_t_stat": float(t_stat),
        "ic_p_value": float(2 * stats.t.sf(abs(t_stat), df=max(n - 2, 1))),
        "hit_rate": float((np.sign(pred) == np.sign(realised)).mean()),
        "mse": float(((pred - realised) ** 2).mean()),
    }


def backtest_ml_signal(forecast: pd.DataFrame, cost_bps: float = 2.0) -> dict:
    """Long/short the sign of the forecast; charge turnover costs."""
    position = np.sign(forecast["prediction"])
    gross = position * forecast["next_return"]
    turnover = position.diff().abs().fillna(position.abs())
    net = gross - turnover * cost_bps / 10_000.0
    vol = net.std() * np.sqrt(252)
    equity = (1 + net).cumprod()
    return {
        "sharpe": float(net.mean() * 252 / vol) if vol > 0 else 0.0,
        "annualised_vol": float(vol),
        "max_drawdown": float((equity / equity.cummax() - 1).min()),
        "total_return": float(equity.iloc[-1] - 1),
        "avg_daily_turnover": float(turnover.mean()),
    }


def train_and_register(prices: pd.Series, registry: ModelRegistry,
                       version: str, alpha: float = 1.0) -> TrainedModel:
    """Train on all data, attach walk-forward metrics, register it."""
    feats = build_features(prices)
    target = prices.pct_change().shift(-1)
    data = feats.join(target.rename("y")).dropna()
    coef, intercept, mu, sd = _ridge_fit(
        data[feats.columns].to_numpy(dtype=float), data["y"].to_numpy(dtype=float), alpha)
    metrics = evaluate_forecast(walk_forward_forecast(prices, alpha=alpha))
    model = TrainedModel(version, list(feats.columns), coef, float(intercept), mu, sd, metrics)
    registry.register(model)
    return model
