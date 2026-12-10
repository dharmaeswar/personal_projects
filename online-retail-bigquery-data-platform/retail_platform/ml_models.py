"""Machine-learning layer over the gold retail marts (added Dec 10, 2026).

Built for the Home Depot Machine Learning 2 (Remote) role, Req200423,
whose JD asks for Python, BigQuery/SQL data work, clustering,
forecasting, anomaly detection and neural-network-adjacent modeling
with scikit-learn / TensorFlow / PyTorch on GCP Vertex AI.

Honesty note: this module runs locally with the Python standard
library only. It mirrors the scikit-learn estimator pattern
(fit / predict, holdout scoring) and the shape of a Vertex AI
prediction endpoint (JSON in, JSON out), but no GCP, Vertex AI,
TensorFlow or PyTorch run is claimed. All data is the project's
seeded synthetic retail data.
"""
from __future__ import annotations

import math
import random
import statistics


# ---------------------------------------------------------------- forecast
class DailyRevenueForecaster:
    """Trend + day-of-week seasonal forecaster for daily revenue.

    Fit on a list of (weekday, revenue) pairs in date order. The trend
    is an ordinary-least-squares line over the day index; seasonality
    is the mean residual per weekday. ``score_holdout`` reports MAE
    against a naive last-value baseline so skill is measured, not
    asserted.
    """

    def __init__(self) -> None:
        self.slope = 0.0
        self.intercept = 0.0
        self.seasonal: dict[int, float] = {}
        self.n_train = 0

    def fit(self, series: list[tuple[int, float]]) -> "DailyRevenueForecaster":
        if len(series) < 14:
            raise ValueError("need at least 14 days to fit trend + seasonality")
        xs = list(range(len(series)))
        ys = [v for _, v in series]
        mx, my = statistics.fmean(xs), statistics.fmean(ys)
        denom = sum((x - mx) ** 2 for x in xs)
        self.slope = (
            sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / denom if denom else 0.0
        )
        self.intercept = my - self.slope * mx
        residuals: dict[int, list[float]] = {}
        for i, (weekday, value) in enumerate(series):
            residuals.setdefault(weekday, []).append(
                value - (self.intercept + self.slope * i)
            )
        self.seasonal = {d: statistics.fmean(r) for d, r in residuals.items()}
        self.n_train = len(series)
        return self

    def predict_one(self, day_index: int, weekday: int) -> float:
        return max(
            0.0,
            self.intercept + self.slope * day_index + self.seasonal.get(weekday, 0.0),
        )

    def predict(self, start_weekday: int, horizon: int) -> list[float]:
        if horizon <= 0:
            raise ValueError("horizon must be positive")
        return [
            self.predict_one(self.n_train + h, (start_weekday + h) % 7)
            for h in range(horizon)
        ]

    def score_holdout(
        self, train: list[tuple[int, float]], holdout: list[tuple[int, float]]
    ) -> dict:
        """Fit on train, score MAE on holdout vs a naive baseline."""
        self.fit(train)
        start_weekday = holdout[0][0]
        preds = self.predict(start_weekday, len(holdout))
        actual = [v for _, v in holdout]
        mae = statistics.fmean(abs(p - a) for p, a in zip(preds, actual))
        naive = train[-1][1]
        naive_mae = statistics.fmean(abs(naive - a) for a in actual)
        return {
            "mae": round(mae, 2),
            "naive_mae": round(naive_mae, 2),
            "beats_naive": mae < naive_mae,
            "holdout_days": len(holdout),
        }


# -------------------------------------------------------------- clustering
class KMeansSegmenter:
    """Deterministic k-means (seeded k-means++ style init) for segments.

    Features are z-score standardized before clustering so spend does
    not swamp order counts. Same seed + same data = same segments.
    """

    def __init__(self, k: int = 3, seed: int = 42, max_iter: int = 100) -> None:
        if k < 1:
            raise ValueError("k must be >= 1")
        self.k, self.seed, self.max_iter = k, seed, max_iter
        self.centroids: list[list[float]] = []
        self.means: list[float] = []
        self.stds: list[float] = []
        self.labels_: list[int] = []
        self.inertia_ = 0.0

    def _standardize(self, rows: list[list[float]]) -> list[list[float]]:
        cols = list(zip(*rows))
        self.means = [statistics.fmean(c) for c in cols]
        self.stds = [statistics.pstdev(c) or 1.0 for c in cols]
        return [
            [(v - self.means[j]) / self.stds[j] for j, v in enumerate(row)]
            for row in rows
        ]

    @staticmethod
    def _dist2(a: list[float], b: list[float]) -> float:
        return sum((x - y) ** 2 for x, y in zip(a, b))

    def fit(self, rows: list[list[float]]) -> "KMeansSegmenter":
        if len(rows) < self.k:
            raise ValueError("fewer rows than clusters")
        data = self._standardize(rows)
        rng = random.Random(self.seed)
        centroids = [list(data[rng.randrange(len(data))])]
        while len(centroids) < self.k:  # k-means++ weighted choice
            weights = [min(self._dist2(p, c) for c in centroids) for p in data]
            total = sum(weights)
            if total == 0:
                centroids.append(list(data[rng.randrange(len(data))]))
                continue
            pick, acc = rng.random() * total, 0.0
            for point, w in zip(data, weights):
                acc += w
                if acc >= pick:
                    centroids.append(list(point))
                    break
        labels = [0] * len(data)
        for _ in range(self.max_iter):
            new_labels = [
                min(range(self.k), key=lambda c: self._dist2(p, centroids[c]))
                for p in data
            ]
            if new_labels == labels and self.centroids:
                break
            labels = new_labels
            for c in range(self.k):
                members = [p for p, lab in zip(data, labels) if lab == c]
                if members:
                    centroids[c] = [
                        statistics.fmean(col) for col in zip(*members)
                    ]
        self.centroids, self.labels_ = centroids, labels
        self.inertia_ = round(
            sum(self._dist2(p, centroids[lab]) for p, lab in zip(data, labels)), 4
        )
        return self

    def predict(self, row: list[float]) -> int:
        z = [(v - self.means[j]) / self.stds[j] for j, v in enumerate(row)]
        return min(range(self.k), key=lambda c: self._dist2(z, self.centroids[c]))

    def segment_sizes(self) -> dict[int, int]:
        sizes: dict[int, int] = {}
        for lab in self.labels_:
            sizes[lab] = sizes.get(lab, 0) + 1
        return dict(sorted(sizes.items()))


# --------------------------------------------------------------- anomalies
def detect_anomalies(values: list[float], z_threshold: float = 3.0) -> list[dict]:
    """Flag points whose |z-score| exceeds the threshold."""
    if len(values) < 3:
        return []
    mean, std = statistics.fmean(values), statistics.pstdev(values)
    if std == 0:
        return []
    return [
        {"index": i, "value": v, "z_score": round((v - mean) / std, 3)}
        for i, v in enumerate(values)
        if abs((v - mean) / std) > z_threshold
    ]


# ------------------------------------------------- prediction endpoint shape
def predict_endpoint(payload: dict) -> dict:
    """Vertex-AI-shaped local prediction endpoint (JSON in, JSON out).

    Accepts {"instances": [{"weekday": int, "day_index": int}, ...],
    "model": {"slope":..,"intercept":..,"seasonal":{..}}} and returns
    {"predictions": [...]}. Mirrors the managed-endpoint contract
    locally; no cloud call is made.
    """
    model = payload.get("model") or {}
    forecaster = DailyRevenueForecaster()
    forecaster.slope = float(model.get("slope", 0.0))
    forecaster.intercept = float(model.get("intercept", 0.0))
    forecaster.seasonal = {
        int(d): float(v) for d, v in (model.get("seasonal") or {}).items()
    }
    predictions = []
    for inst in payload.get("instances", []):
        weekday = int(inst["weekday"])
        if not 0 <= weekday <= 6:
            raise ValueError("weekday must be 0-6")
        predictions.append(
            round(forecaster.predict_one(int(inst["day_index"]), weekday), 2)
        )
    return {"predictions": predictions}


def seeded_demo() -> dict:
    """Deterministic end-to-end demo over synthetic daily revenue."""
    rng = random.Random(42)
    series = []
    for day in range(180):
        weekday = day % 7
        weekend_lift = 900.0 if weekday >= 5 else 0.0
        revenue = 4000.0 + 6.0 * day + weekend_lift + rng.gauss(0, 250)
        series.append((weekday, round(max(revenue, 0.0), 2)))
    # plant two anomalies so detection has something real to find
    series[60] = (series[60][0], series[60][1] * 3)
    series[150] = (series[150][0], series[150][1] * 0.1)
    train, holdout = series[:150], series[150:]
    forecast = DailyRevenueForecaster().score_holdout(train, holdout)
    customers = [
        [rng.randint(1, 30), round(rng.uniform(50, 5000), 2)] for _ in range(400)
    ]
    segmenter = KMeansSegmenter(k=3, seed=42).fit(customers)
    anomalies = detect_anomalies([v for _, v in series], z_threshold=2.5)
    return {
        "forecast": forecast,
        "segment_sizes": segmenter.segment_sizes(),
        "inertia": segmenter.inertia_,
        "anomaly_indexes": [a["index"] for a in anomalies],
        "customers": len(customers),
        "days": len(series),
    }


if __name__ == "__main__":
    print(seeded_demo())
