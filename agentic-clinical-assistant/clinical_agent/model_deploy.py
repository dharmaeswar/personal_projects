"""Database-to-deployment pipeline for clinical scikit-learn models.

Added Dec 9, 2026 for the Cedars-Sinai Data Scientist (Req 22287)
application. The posting asks for database-to-deployment pipelines in
Python/SQL, production model deployment, code testing and validation,
exploratory analysis, standard scikit-learn models (regression, time
series, Random Forest, SVM, Naive Bayes), and Tableau/Fabric-style
visualization. This module is that shape at demo scale:

1. SQL extract — the documented Oracle-style query that builds the
   feature table from an EMR warehouse (run here over seeded data).
2. Train — Linear Regression (length of stay), Random Forest, SVM and
   Gaussian Naive Bayes (30-day readmission), plus a time-series trend
   forecast of monthly utilization.
3. Evaluate — holdout metrics only; nothing is scored on its own
   training rows.
4. Gate — a model ships only when every metric clears its threshold;
   otherwise the run is HELD with named reasons.
5. Model card + monitoring dashboard spec — the deployment artifact
   and the Tableau/Fabric-style spec a care-operations team would watch.

All data is synthetic and seeded (NumPy default_rng, seed 42). Patient
references are opaque ``PAT-###`` IDs; there are no names, MRNs, dates
of birth, or real health records. XGBoost is named in the posting but
is NOT trained here: the library is not installed in this demo
environment, so the registry lists it as a candidate, not a result.
"""

import json

import numpy as np
from sklearn.ensemble import RandomForestClassifier
from sklearn.linear_model import LinearRegression
from sklearn.metrics import accuracy_score, f1_score, mean_absolute_error, r2_score
from sklearn.model_selection import train_test_split
from sklearn.naive_bayes import GaussianNB
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.svm import SVC

SEED = 42
N_PATIENTS = 400

# Deployment gate: a model ships only when every metric clears its bar.
GATE = {
    "regression_r2_min": 0.30,
    "regression_mae_max": 2.0,
    "classifier_accuracy_min": 0.70,
    "classifier_f1_min": 0.60,
    "timeseries_mape_max": 0.15,
}

FEATURE_NAMES = [
    "age",
    "comorbidity_count",
    "prior_visits_12m",
    "lab_abnormal_count",
    "medication_count",
    "days_since_last_visit",
]


def sql_feature_extract():
    """Oracle-style SQL that defines the feature extract.

    In production this runs against the EMR warehouse (Oracle/Redshift);
    here the same columns are generated from seeded synthetic data so
    the pipeline is runnable and testable without a database.
    """
    return """-- Feature extract: one row per patient, EMR warehouse (Oracle)
SELECT
    p.patient_id,
    p.age,
    COUNT(DISTINCT d.condition_code) AS comorbidity_count,
    COUNT(DISTINCT e.encounter_id) AS prior_visits_12m,
    SUM(CASE WHEN l.flag = 'ABNORMAL' THEN 1 ELSE 0 END) AS lab_abnormal_count,
    COUNT(DISTINCT m.medication_id) AS medication_count,
    TRUNC(SYSDATE) - MAX(e.encounter_date) AS days_since_last_visit,
    MAX(a.length_of_stay_days) AS length_of_stay_days,
    MAX(CASE WHEN a.readmitted_30d = 'Y' THEN 1 ELSE 0 END) AS readmitted_30d
FROM patients p
LEFT JOIN diagnoses d ON d.patient_id = p.patient_id
LEFT JOIN encounters e
    ON e.patient_id = p.patient_id
    AND e.encounter_date >= ADD_MONTHS(TRUNC(SYSDATE), -12)
LEFT JOIN labs l ON l.patient_id = p.patient_id
LEFT JOIN medications m ON m.patient_id = p.patient_id
LEFT JOIN admissions a ON a.patient_id = p.patient_id
GROUP BY p.patient_id, p.age
"""


def build_dataset(n=N_PATIENTS, seed=SEED):
    """Seeded synthetic patient-feature table and both targets.

    Returns (X, y_length_of_stay, y_readmitted, patient_ids). The
    targets are deterministic functions of the features plus seeded
    noise, so the same seed always rebuilds the same table.
    """
    rng = np.random.default_rng(seed)
    age = rng.integers(19, 90, size=n).astype(float)
    comorbidity = rng.poisson(1.6, size=n).astype(float)
    prior_visits = rng.poisson(3.0, size=n).astype(float)
    lab_abnormal = rng.poisson(1.2, size=n).astype(float)
    medications = rng.poisson(4.0, size=n).astype(float)
    days_since = rng.integers(1, 365, size=n).astype(float)
    X = np.column_stack(
        [age, comorbidity, prior_visits, lab_abnormal, medications, days_since]
    )
    stay = (
        1.5
        + 0.02 * age
        + 0.9 * comorbidity
        + 0.4 * prior_visits
        + 0.5 * lab_abnormal
        + rng.normal(0, 1.0, size=n)
    )
    y_reg = np.clip(stay, 0.5, 21.0)
    logit = (
        -2.2
        + 0.35 * comorbidity
        + 0.25 * prior_visits
        + 0.30 * lab_abnormal
        + 0.10 * medications
        + rng.normal(0, 0.5, size=n)
    )
    y_clf = (logit > 0).astype(int)
    patient_ids = [f"PAT-{1000 + i}" for i in range(n)]
    return X, y_reg, y_clf, patient_ids


def build_monthly_utilization(months=24, seed=SEED):
    """Seeded monthly utilization counts with trend + yearly seasonality."""
    rng = np.random.default_rng(seed)
    t = np.arange(months, dtype=float)
    counts = (
        120.0
        + 2.5 * t
        + 18.0 * np.sin(2 * np.pi * t / 12.0)
        + rng.normal(0, 6.0, size=months)
    )
    return np.clip(counts, 50.0, None)


def forecast_utilization(counts, horizon=3, holdout=6):
    """Linear-trend forecast; MAPE is measured on the held-out tail only."""
    t = np.arange(len(counts), dtype=float)
    train_t, test_t = t[:-holdout], t[-holdout:]
    train_y, test_y = counts[:-holdout], counts[-holdout:]
    model = LinearRegression().fit(train_t.reshape(-1, 1), train_y)
    pred_test = model.predict(test_t.reshape(-1, 1))
    mape = float(np.mean(np.abs(test_y - pred_test) / test_y))
    future_t = np.arange(len(counts), len(counts) + horizon, dtype=float)
    future = model.predict(future_t.reshape(-1, 1))
    return {
        "mape": mape,
        "holdout_actual": [round(float(v), 1) for v in test_y],
        "holdout_predicted": [round(float(v), 1) for v in pred_test],
        "forecast_next_months": [round(float(v), 1) for v in future],
        "trend_per_month": round(float(model.coef_[0]), 3),
    }


def train_models(X, y_reg, y_clf, seed=SEED):
    """Train the four scikit-learn models on a fixed 75/25 split."""
    X_train, X_test, yr_train, yr_test, yc_train, yc_test = train_test_split(
        X, y_reg, y_clf, test_size=0.25, random_state=seed
    )
    results = {}

    reg = LinearRegression().fit(X_train, yr_train)
    pred_reg = reg.predict(X_test)
    results["linear_regression_length_of_stay"] = {
        "task": "regression",
        "target": "length_of_stay_days",
        "r2": round(float(r2_score(yr_test, pred_reg)), 4),
        "mae_days": round(float(mean_absolute_error(yr_test, pred_reg)), 4),
        "n_test": len(yr_test),
    }

    rf = RandomForestClassifier(n_estimators=100, random_state=seed).fit(
        X_train, yc_train
    )
    pred_rf = rf.predict(X_test)
    results["random_forest_readmission"] = {
        "task": "classification",
        "target": "readmitted_30d",
        "accuracy": round(float(accuracy_score(yc_test, pred_rf)), 4),
        "f1": round(float(f1_score(yc_test, pred_rf, zero_division=0)), 4),
        "n_test": len(yc_test),
    }

    svm = make_pipeline(StandardScaler(), SVC(random_state=seed)).fit(
        X_train, yc_train
    )
    pred_svm = svm.predict(X_test)
    results["svm_readmission"] = {
        "task": "classification",
        "target": "readmitted_30d",
        "accuracy": round(float(accuracy_score(yc_test, pred_svm)), 4),
        "f1": round(float(f1_score(yc_test, pred_svm, zero_division=0)), 4),
        "n_test": len(yc_test),
    }

    nb = GaussianNB().fit(X_train, yc_train)
    pred_nb = nb.predict(X_test)
    results["naive_bayes_readmission"] = {
        "task": "classification",
        "target": "readmitted_30d",
        "accuracy": round(float(accuracy_score(yc_test, pred_nb)), 4),
        "f1": round(float(f1_score(yc_test, pred_nb, zero_division=0)), 4),
        "n_test": len(yc_test),
    }
    return results


def deployment_gate(model_results, timeseries):
    """DEPLOY only when every metric clears its threshold; else HOLD."""
    reasons = []
    reg = model_results["linear_regression_length_of_stay"]
    if reg["r2"] < GATE["regression_r2_min"]:
        reasons.append(f"regression R2 {reg['r2']} below {GATE['regression_r2_min']}")
    if reg["mae_days"] > GATE["regression_mae_max"]:
        reasons.append(
            f"regression MAE {reg['mae_days']} days above {GATE['regression_mae_max']}"
        )
    for name in (
        "random_forest_readmission",
        "svm_readmission",
        "naive_bayes_readmission",
    ):
        m = model_results[name]
        if m["accuracy"] < GATE["classifier_accuracy_min"]:
            reasons.append(
                f"{name} accuracy {m['accuracy']} below "
                f"{GATE['classifier_accuracy_min']}"
            )
        if m["f1"] < GATE["classifier_f1_min"]:
            reasons.append(
                f"{name} F1 {m['f1']} below {GATE['classifier_f1_min']}"
            )
    if timeseries["mape"] > GATE["timeseries_mape_max"]:
        reasons.append(
            f"time-series MAPE {timeseries['mape']:.3f} above "
            f"{GATE['timeseries_mape_max']}"
        )
    return {"verdict": "HOLD" if reasons else "DEPLOY", "reasons": reasons}


def monitoring_dashboard_spec():
    """Tableau / Fabric-style spec for watching the deployed models."""
    return {
        "dashboard": "Clinical model monitoring",
        "tool": "Tableau / Microsoft Fabric",
        "panels": [
            {
                "title": "Readmission model accuracy by week",
                "metric": "accuracy",
                "grain": "weekly",
                "alert_below": GATE["classifier_accuracy_min"],
            },
            {
                "title": "Length-of-stay MAE by week",
                "metric": "mae_days",
                "grain": "weekly",
                "alert_above": GATE["regression_mae_max"],
            },
            {
                "title": "Prediction volume and feature drift",
                "metric": "prediction_count",
                "grain": "daily",
                "alert": "flag when any feature mean shifts over 10% week on week",
            },
            {
                "title": "Monthly utilization vs forecast",
                "metric": "utilization_count",
                "grain": "monthly",
                "alert_above_mape": GATE["timeseries_mape_max"],
            },
        ],
    }


def model_card(model_results, timeseries, gate, n_patients=N_PATIENTS):
    """Deployment artifact: what was trained, how it scored, can it ship."""
    return {
        "project": "Agentic Clinical Assistant — model deployment pipeline",
        "data": {
            "rows": n_patients,
            "features": FEATURE_NAMES,
            "synthetic": True,
            "seed": SEED,
        },
        "models": model_results,
        "time_series": timeseries,
        "gate": gate,
        "candidates_not_trained": [
            {
                "model": "XGBoost",
                "reason": "named in the Cedars-Sinai posting; not trained "
                "here because the xgboost library is not installed in "
                "this demo environment",
            }
        ],
        "monitoring_dashboard": monitoring_dashboard_spec(),
    }


def run_deployment_pipeline(n=N_PATIENTS, seed=SEED):
    """Full database-to-deployment run; returns the model card dict."""
    X, y_reg, y_clf, _ = build_dataset(n=n, seed=seed)
    model_results = train_models(X, y_reg, y_clf, seed=seed)
    timeseries = forecast_utilization(build_monthly_utilization(seed=seed))
    gate = deployment_gate(model_results, timeseries)
    return model_card(model_results, timeseries, gate, n_patients=n)


if __name__ == "__main__":
    card = run_deployment_pipeline()
    print(json.dumps(card, indent=2))
