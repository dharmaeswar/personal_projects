"""Reservation-to-order conversion and unit-level price sensitivity.

Added Dec 7, 2026 for the Rivian — Sr. Data Scientist, Demand Planning
(Forecasting & Execution) role (Req 35981, Irvine, CA), whose demand plan
needs reservation-to-order conversion by customer cohort and unit-level
price sensitivity by vehicle variant and option, validated by backtesting.

The module works on the same seeded synthetic catalogue as the rest of the
project (styles stand in for vehicle variants, regions for delivery
regions). Nothing here is real Rivian data: reservations, prices and
conversions are generated from fixed seeds in `data_gen.py`.

What it does:

1. **Cohort conversion** — conversion rate per reservation cohort (and per
   variant) with Wilson score intervals, so a rate from a small cohort is
   never quoted as if it were precise.
2. **Conversion model** — logistic regression on price, variant and option,
   trained on earlier cohorts and scored on later ones (a time-based
   holdout, the same backtesting discipline as the forecast module).
3. **Price elasticity** — per-variant log-log OLS of weekly reservation
   volume on price, with trend and seasonality controls; the elasticity
   turns a planned price change into an expected demand change.
4. **Expected orders** — open reservations weighted by their cohort /
   variant conversion rate, the number the weekly planning cycle actually
   builds against.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
from scipy.stats import norm
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, roc_auc_score

# True elasticities baked into the synthetic generator (data_gen.py); the
# fitted values in the tests are checked against these, with tolerance.
TRUE_ELASTICITY = {"style_A": -1.4, "style_B": -1.1, "style_C": -0.9, "style_D": -0.7}


def wilson_interval(k: int, n: int, confidence: float = 0.95) -> tuple[float, float]:
    """Wilson score interval for a binomial proportion."""
    if n == 0:
        return 0.0, 0.0
    z = float(norm.ppf(1 - (1 - confidence) / 2))
    p = k / n
    denom = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denom
    half = z * np.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    return float(max(0.0, centre - half)), float(min(1.0, centre + half))


def cohort_conversion(reservations: pd.DataFrame) -> pd.DataFrame:
    """Conversion rate per reservation cohort week, with Wilson intervals.

    Rows are cohorts with at least one reservation; a cohort whose
    reservations are all still open is excluded by the caller (see
    `expected_orders`) — here every reservation has a resolved outcome.
    """
    rows = []
    for week, grp in reservations.groupby("cohort_week"):
        n = len(grp)
        k = int(grp["converted"].sum())
        low, high = wilson_interval(k, n)
        rows.append({"cohort_week": int(week), "reservations": n,
                     "orders": k, "conversion_rate": k / n if n else 0.0,
                     "ci_low": low, "ci_high": high})
    return pd.DataFrame(rows).sort_values("cohort_week").reset_index(drop=True)


def conversion_by_variant(reservations: pd.DataFrame) -> pd.DataFrame:
    """Conversion rate per variant (and option), with Wilson intervals."""
    rows = []
    for (variant, option), grp in reservations.groupby(["variant", "option"]):
        n = len(grp)
        k = int(grp["converted"].sum())
        low, high = wilson_interval(k, n)
        rows.append({"variant": variant, "option": option, "reservations": n,
                     "orders": k, "conversion_rate": k / n if n else 0.0,
                     "ci_low": low, "ci_high": high})
    return pd.DataFrame(rows).sort_values(["variant", "option"]).reset_index(drop=True)


def _conversion_features(reservations: pd.DataFrame) -> tuple[pd.DataFrame, pd.Series]:
    """Price (log) and variant dummies -> converted flag.

    Option is deliberately NOT a dummy: an option's price is its signal, so
    giving the model an option dummy would absorb the very price effect the
    coefficient is meant to measure. The log-price coefficient is then the
    within-variant price effect on conversion.
    """
    df = reservations.copy()
    df["log_price"] = np.log(df["price"])
    X = pd.get_dummies(df[["log_price", "variant"]],
                       columns=["variant"], drop_first=True, dtype=float)
    return X, df["converted"].astype(int)


def fit_conversion_model(reservations: pd.DataFrame,
                         holdout_weeks: int = 8) -> dict:
    """Logistic conversion model, trained on early cohorts, scored on late ones.

    Time-based split (no shuffling): the last `holdout_weeks` cohorts are the
    holdout, so the score measures how the model does on future reservations.
    """
    max_week = int(reservations["cohort_week"].max())
    train = reservations[reservations["cohort_week"] <= max_week - holdout_weeks]
    test = reservations[reservations["cohort_week"] > max_week - holdout_weeks]
    X_train, y_train = _conversion_features(train)
    X_test, y_test = _conversion_features(test)
    # Align dummy columns: a variant/option absent from the holdout still
    # needs its column (filled with zeros).
    X_test = X_test.reindex(columns=X_train.columns, fill_value=0.0)
    model = LogisticRegression(max_iter=1000, C=1.0)
    model.fit(X_train, y_train)
    proba = model.predict_proba(X_test)[:, 1]
    pred = (proba >= 0.5).astype(int)
    coefs = dict(zip(X_train.columns, np.round(model.coef_[0], 3)))
    return {
        "coefficients": coefs,
        "intercept": float(model.intercept_[0]),
        "holdout_accuracy": float(accuracy_score(y_test, pred)),
        "holdout_auc": float(roc_auc_score(y_test, proba)),
        "holdout_n": int(len(test)),
        "holdout_conversion_rate": float(y_test.mean()),
        "log_price_coefficient": float(coefs.get("log_price", float("nan"))),
    }


def weekly_variant_volume(reservations: pd.DataFrame) -> pd.DataFrame:
    """Weekly reservation volume and mean price per variant."""
    rows = []
    for (variant, week), grp in reservations.groupby(["variant", "cohort_week"]):
        rows.append({"variant": variant, "week": int(week),
                     "reservations": len(grp), "mean_price": float(grp["price"].mean())})
    return pd.DataFrame(rows).sort_values(["variant", "week"]).reset_index(drop=True)


def price_elasticity(reservations: pd.DataFrame) -> pd.DataFrame:
    """Per-variant log-log OLS elasticity of reservation volume on price.

    log(volume) ~ log(price) + trend + annual seasonality. A negative
    elasticity means higher prices cut reservation volume; the fitted value
    is checked against the generator's true elasticity in the tests.
    """
    import statsmodels.api as sm

    vol = weekly_variant_volume(reservations)
    rows = []
    for variant, grp in vol.groupby("variant"):
        grp = grp.sort_values("week").reset_index(drop=True)
        y = np.log(grp["reservations"].clip(lower=1))
        X = pd.DataFrame({
            "const": 1.0,
            "log_price": np.log(grp["mean_price"]),
            "trend": np.arange(len(grp), dtype=float),
            "sin52": np.sin(2 * np.pi * np.arange(len(grp)) / 52.0),
            "cos52": np.cos(2 * np.pi * np.arange(len(grp)) / 52.0),
        })
        model = sm.OLS(y, X).fit()
        rows.append({
            "variant": variant,
            "elasticity": float(model.params["log_price"]),
            "elasticity_p_value": float(model.pvalues["log_price"]),
            "r_squared": float(model.rsquared),
            "n_weeks": int(len(grp)),
        })
    return pd.DataFrame(rows).sort_values("variant").reset_index(drop=True)


def demand_change_from_price(elasticity: float, price_change_pct: float) -> float:
    """Expected % demand change for a % price change, from a log-log elasticity."""
    return float(elasticity * price_change_pct)


def expected_orders(open_reservations: pd.DataFrame,
                    conversion_table: pd.DataFrame) -> pd.DataFrame:
    """Expected orders from still-open reservations, by variant.

    Each open reservation is weighted by its variant's observed conversion
    rate; the sum is the expected order count the planning cycle builds
    against, with a Wilson-based range from the rate's confidence interval.
    """
    rates = conversion_table.set_index("variant")["conversion_rate"]
    lows = conversion_table.set_index("variant")["ci_low"]
    highs = conversion_table.set_index("variant")["ci_high"]
    rows = []
    for variant, grp in open_reservations.groupby("variant"):
        n = len(grp)
        rows.append({
            "variant": variant,
            "open_reservations": n,
            "expected_orders": float(n * rates[variant]),
            "expected_orders_low": float(n * lows[variant]),
            "expected_orders_high": float(n * highs[variant]),
        })
    return pd.DataFrame(rows).sort_values("variant").reset_index(drop=True)


def backtest_conversion(reservations: pd.DataFrame, n_folds: int = 3,
                        holdout_weeks: int = 8) -> pd.DataFrame:
    """Rolling-origin backtest of the conversion model.

    Each fold fits the logistic conversion model on cohorts up to a cut week
    and scores its mean predicted conversion against the realised rate over
    the next `holdout_weeks` cohorts. The model conditions on price, so a
    planned price change does not break it the way a flat historical rate
    would — fold 1 spans the mid-year price step, which is exactly the case
    a flat rate gets wrong.
    """
    max_week = int(reservations["cohort_week"].max())
    rows = []
    for fold in range(n_folds):
        cut = max_week - (n_folds - fold) * holdout_weeks
        if cut <= 0:
            continue
        train = reservations[reservations["cohort_week"] <= cut]
        test = reservations[(reservations["cohort_week"] > cut)
                            & (reservations["cohort_week"] <= cut + holdout_weeks)]
        if len(test) == 0:
            continue
        X_train, y_train = _conversion_features(train)
        X_test, _ = _conversion_features(test)
        X_test = X_test.reindex(columns=X_train.columns, fill_value=0.0)
        model = LogisticRegression(max_iter=1000, C=1.0)
        model.fit(X_train, y_train)
        pred_rate = float(model.predict_proba(X_test)[:, 1].mean())
        actual_rate = float(test["converted"].mean())
        rows.append({"fold": fold + 1, "cut_week": cut,
                     "predicted_rate": pred_rate, "actual_rate": actual_rate,
                     "abs_error": abs(pred_rate - actual_rate),
                     "test_n": int(len(test))})
    return pd.DataFrame(rows)
