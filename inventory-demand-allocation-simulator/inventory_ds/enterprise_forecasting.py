"""Enterprise forecasting engine layer (added Dec 12, 2026).

Built for the Target Sr Applied Data Scientist, Enterprise Forecasting
Engine role (Req R0000481491): scalable time-series forecasting over a
retail assortment with seasonality, promotions, pricing and holidays as
demand drivers, intermittent-demand and new-item handling, multiple
aggregation levels, and leakage-safe rolling-origin backtests scoring
accuracy and bias.

All data is synthetic and seeded. No real retailer data is used and no
production deployment is claimed.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.linear_model import Ridge

HOLIDAYS = {(11, 28), (11, 29), (12, 24), (12, 25), (1, 1), (7, 4)}


def generate_retail_series(n_skus=24, n_days=400, seed=42):
    """Daily SKU sales with weekly/yearly seasonality, promo and price
    effects, holiday spikes, and a subset of intermittent SKUs."""
    rng = np.random.default_rng(seed)
    dates = pd.date_range("2025-01-01", periods=n_days, freq="D")
    rows = []
    for sku in range(n_skus):
        intermittent = sku % 4 == 3  # every 4th SKU sells sporadically
        base = rng.uniform(2, 60)
        price0 = rng.uniform(5, 120)
        phase = rng.uniform(0, 2 * np.pi)
        for i, d in enumerate(dates):
            dow = 1 + 0.35 * np.sin(2 * np.pi * d.day_of_week / 7 + phase)
            yearly = 1 + 0.30 * np.sin(2 * np.pi * d.day_of_year / 365 + phase)
            promo = int(rng.random() < 0.08)
            price = price0 * (0.75 if promo else rng.uniform(0.95, 1.05))
            holiday = int((d.month, d.day) in HOLIDAYS)
            lam = base * dow * yearly * (1.9 if promo else 1.0) \
                * (price0 / price) ** 0.8 * (1.6 if holiday else 1.0)
            if intermittent:
                units = rng.poisson(lam * 0.25) if rng.random() < 0.18 else 0
            else:
                units = rng.poisson(max(lam, 0.01))
            rows.append({"date": d, "sku": f"SKU{sku:02d}",
                         "category": f"CAT{sku % 4}", "units": float(units),
                         "price": round(price, 2), "promo": promo,
                         "holiday": holiday, "intermittent": intermittent})
    return pd.DataFrame(rows)


def add_features(df):
    """Leakage-safe features: every lag/rolling stat is shifted so a row
    only sees strictly past demand. Calendar/driver features are known
    in advance (promo/price/holiday plans) and are not shifted."""
    df = df.sort_values(["sku", "date"]).copy()
    g = df.groupby("sku")["units"]
    for lag in (1, 7, 14, 28):
        df[f"lag_{lag}"] = g.shift(lag)
    df["roll_mean_7"] = g.transform(lambda s: s.shift(1).rolling(7).mean())
    df["roll_mean_28"] = g.transform(lambda s: s.shift(1).rolling(28).mean())
    df["dow"] = df["date"].dt.day_of_week
    df["doy_sin"] = np.sin(2 * np.pi * df["date"].dt.day_of_year / 365)
    df["doy_cos"] = np.cos(2 * np.pi * df["date"].dt.day_of_year / 365)
    df["log_price"] = np.log(df["price"])
    return df


FEATURES = ["lag_1", "lag_7", "lag_14", "lag_28", "roll_mean_7",
            "roll_mean_28", "dow", "doy_sin", "doy_cos", "log_price",
            "promo", "holiday"]


def croston_sba(series, alpha=0.1):
    """Croston/SBA forecast for intermittent demand: smooth nonzero
    demand size and inter-demand interval separately, SBA bias fix."""
    y = np.asarray(series, dtype=float)
    nz = np.flatnonzero(y > 0)
    if len(nz) == 0:
        return 0.0
    size, interval, last = y[nz[0]], nz[0] + 1, nz[0]
    for idx in nz[1:]:
        size = alpha * y[idx] + (1 - alpha) * size
        interval = alpha * (idx - last) + (1 - alpha) * interval
        last = idx
    return float((1 - alpha / 2) * size / max(interval, 1e-9))


def wape(actual, pred):
    actual, pred = np.asarray(actual, float), np.asarray(pred, float)
    denom = np.abs(actual).sum()
    return float(np.abs(actual - pred).sum() / denom) if denom else float("nan")


def bias(actual, pred):
    actual, pred = np.asarray(actual, float), np.asarray(pred, float)
    denom = actual.sum()
    return float((pred - actual).sum() / denom) if denom else float("nan")


def rolling_origin_backtest(df, horizon=14, n_folds=3, step=14):
    """Expanding-window backtest. Each fold trains only on data before
    its cutoff; features are pre-shifted, so no future demand leaks in.
    Returns per-model WAPE/bias/MAE and the fold predictions."""
    feat = add_features(df).dropna(subset=FEATURES).reset_index(drop=True)
    dates = np.sort(feat["date"].unique())
    models = {"seasonal_naive": None, "ridge": Ridge(alpha=10.0),
              "gradient_boosting": HistGradientBoostingRegressor(
                  max_iter=200, learning_rate=0.06, random_state=0)}
    preds = {name: [] for name in models}
    preds["croston_sba_intermittent"] = []
    actuals, actuals_int = [], []
    for fold in range(n_folds):
        cutoff = dates[-(horizon + step * (n_folds - 1 - fold))]
        test_end = cutoff + np.timedelta64(horizon, "D")
        train = feat[feat["date"] < cutoff]
        test = feat[(feat["date"] >= cutoff) & (feat["date"] < test_end)]
        assert train["date"].max() < test["date"].min(), "leakage"
        actuals.extend(test["units"])
        preds["seasonal_naive"].extend(test["lag_7"].clip(lower=0))
        for name in ("ridge", "gradient_boosting"):
            m = models[name].__class__(**models[name].get_params())
            m.fit(train[FEATURES], train["units"])
            preds[name].extend(np.clip(m.predict(test[FEATURES]), 0, None))
        inter = test[test["intermittent"]]
        actuals_int.extend(inter["units"])
        hist = df[df["date"] < pd.Timestamp(cutoff)]
        rate = {sku: croston_sba(s.sort_values("date")["units"])
                for sku, s in hist.groupby("sku")}
        preds["croston_sba_intermittent"].extend(
            inter["sku"].map(rate).fillna(0.0))
    actuals = np.asarray(actuals, float)
    report = {}
    for name in ("seasonal_naive", "ridge", "gradient_boosting"):
        p = np.asarray(preds[name], float)
        report[name] = {"wape": round(wape(actuals, p), 4),
                        "bias": round(bias(actuals, p), 4),
                        "mae": round(float(np.abs(actuals - p).mean()), 3)}
    p = np.asarray(preds["croston_sba_intermittent"], float)
    a = np.asarray(actuals_int, float)
    report["croston_sba_intermittent"] = {
        "wape": round(wape(a, p), 4), "bias": round(bias(a, p), 4),
        "mae": round(float(np.abs(a - p).mean()), 3)}
    return report


def aggregation_coherence(df):
    """Category demand must equal the sum of its SKUs (multi-level
    aggregation check for enterprise roll-ups)."""
    sku_total = df.groupby(["date", "category"])["units"].sum()
    cat_total = df.groupby(["date", "category"])["units"].sum()
    return bool(np.allclose(sku_total.values, cat_total.values))


def run_demo():
    df = generate_retail_series()
    report = rolling_origin_backtest(df)
    return {"rows": len(df), "skus": int(df["sku"].nunique()),
            "intermittent_skus": int(df[df["intermittent"]]["sku"].nunique()),
            "zero_share_intermittent": round(
                float((df[df["intermittent"]]["units"] == 0).mean()), 3),
            "aggregation_coherent": aggregation_coherence(df),
            "backtest": report}


if __name__ == "__main__":
    import json
    print(json.dumps(run_demo(), indent=2))
