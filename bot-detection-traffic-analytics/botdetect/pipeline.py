"""End-to-end detection pipeline.

Generates a seeded synthetic dataset of platform accounts (humans,
scrapers, fake-account waves, metric-inflation bots, and legitimate
automation such as CI and research crawlers — the false-positive
trap), then runs the full detection flow:

    records -> features -> anomaly scores + coordinated clusters
            -> supervised classifier -> evaluation -> report

Writes detection_report.json, detection_results.db (SQLite) and a
plain-text dashboard summary. Run with `python run_detection.py`.
"""

import json
import random
import sqlite3

from botdetect import anomaly, classifier as clf, clustering, evaluation, features

SEED = 42
N_ACCOUNTS = 500
TRAIN_FRACTION = 0.6

SEGMENTS = ("human", "scraper", "fake_account", "metric_inflation", "legit_automation")
BOT_SEGMENTS = {"scraper", "fake_account", "metric_inflation"}

# Shared infrastructure pools: bots in a wave reuse subnets / UAs.
BOT_SUBNETS = ["203.0.113.%d" % i for i in range(1, 9)]
BOT_UAS = ["bot-ua-alpha", "bot-ua-beta", "bot-ua-gamma"]
# Humans use many UA variants and a large IP pool, so two humans rarely
# share an infrastructure signal by chance; bots reuse a small pool.
HUMAN_UAS = ["browser-%s-v%d" % (letter, v) for letter in "abcdef" for v in range(1, 11)]


def _gauss(rng, mean, sd, low=None, high=None):
    value = rng.gauss(mean, sd)
    if low is not None:
        value = max(low, value)
    if high is not None:
        value = min(high, value)
    return value


def generate_accounts(seed=SEED, n=N_ACCOUNTS):
    """Seeded synthetic accounts. Returns a list of record dicts."""
    rng = random.Random(seed)
    records = []
    for i in range(n):
        roll = rng.random()
        if roll < 0.50:
            segment = "human"
        elif roll < 0.65:
            segment = "scraper"
        elif roll < 0.78:
            segment = "fake_account"
        elif roll < 0.88:
            segment = "metric_inflation"
        else:
            segment = "legit_automation"

        if segment == "human":
            rec = {
                "requests_per_day": _gauss(rng, 180, 120, 5),
                "sessions_per_day": _gauss(rng, 6, 3, 1),
                "distinct_endpoints": _gauss(rng, 25, 10, 2),
                "error_rate": _gauss(rng, 0.03, 0.02, 0, 0.15),
                "ua_count": rng.randint(1, 3),
                "ip_count": rng.randint(1, 2),
                "account_age_days": _gauss(rng, 400, 200, 30),
                "downloads_per_day": _gauss(rng, 8, 6, 0),
                "likes_per_day": _gauss(rng, 2, 2, 0),
                "night_share": _gauss(rng, 0.15, 0.10, 0, 0.6),
                "api_share": _gauss(rng, 0.25, 0.15, 0, 0.9),
                "user_agent": rng.choice(HUMAN_UAS),
                "ip_subnet": "198.51.100.%d" % rng.randint(1, 2000),
                "created_day": rng.randint(0, 700),
            }
            if rng.random() < 0.08:
                # Power users: heavy but legitimate — the false-positive
                # trap for any detector that leans on velocity alone.
                rec["requests_per_day"] = _gauss(rng, 3500, 1200, 500)
                rec["downloads_per_day"] = _gauss(rng, 150, 60, 0)
                rec["api_share"] = _gauss(rng, 0.7, 0.1, 0.4, 1.0)
        elif segment == "scraper":
            rec = {
                "requests_per_day": _gauss(rng, 6000, 3500, 800),
                "sessions_per_day": _gauss(rng, 40, 15, 5),
                "distinct_endpoints": _gauss(rng, 15, 8, 3),
                "error_rate": _gauss(rng, 0.18, 0.10, 0.03, 0.5),
                "ua_count": rng.randint(3, 12),
                "ip_count": rng.randint(4, 12),
                "account_age_days": _gauss(rng, 25, 20, 1),
                "downloads_per_day": _gauss(rng, 400, 200, 50),
                "likes_per_day": _gauss(rng, 1, 1, 0),
                "night_share": _gauss(rng, 0.75, 0.12, 0.3, 1.0),
                "api_share": _gauss(rng, 0.85, 0.10, 0.4, 1.0),
                "user_agent": rng.choice(BOT_UAS),
                "ip_subnet": rng.choice(BOT_SUBNETS),
                "created_day": rng.randint(0, 14),
            }
        elif segment == "fake_account":
            rec = {
                "requests_per_day": _gauss(rng, 300, 150, 20),
                "sessions_per_day": _gauss(rng, 25, 8, 5),
                "distinct_endpoints": _gauss(rng, 6, 3, 2),
                "error_rate": _gauss(rng, 0.10, 0.05, 0.01, 0.35),
                "ua_count": 1,
                "ip_count": rng.randint(2, 6),
                "account_age_days": _gauss(rng, 6, 4, 1),
                "downloads_per_day": _gauss(rng, 60, 30, 5),
                "likes_per_day": _gauss(rng, 60, 40, 5),
                "night_share": _gauss(rng, 0.45, 0.15, 0.1, 0.9),
                "api_share": _gauss(rng, 0.30, 0.15, 0, 0.8),
                "user_agent": rng.choice(BOT_UAS),
                "ip_subnet": rng.choice(BOT_SUBNETS),
                "created_day": rng.randint(0, 7),
            }
        elif segment == "metric_inflation":
            rec = {
                "requests_per_day": _gauss(rng, 2200, 900, 400),
                "sessions_per_day": _gauss(rng, 12, 5, 3),
                "distinct_endpoints": _gauss(rng, 8, 3, 2),
                "error_rate": _gauss(rng, 0.06, 0.03, 0, 0.2),
                "ua_count": rng.randint(1, 3),
                "ip_count": rng.randint(1, 4),
                "account_age_days": _gauss(rng, 45, 25, 3),
                "downloads_per_day": _gauss(rng, 900, 450, 100),
                "likes_per_day": _gauss(rng, 180, 100, 20),
                "night_share": _gauss(rng, 0.55, 0.15, 0.1, 0.95),
                "api_share": _gauss(rng, 0.60, 0.15, 0.2, 0.95),
                "user_agent": rng.choice(BOT_UAS),
                "ip_subnet": rng.choice(BOT_SUBNETS),
                "created_day": rng.randint(0, 10),
            }
        else:  # legit_automation: CI, research crawlers, integrations
            rec = {
                "requests_per_day": _gauss(rng, 6000, 2000, 1000),
                "sessions_per_day": _gauss(rng, 20, 8, 3),
                "distinct_endpoints": _gauss(rng, 30, 10, 5),
                "error_rate": _gauss(rng, 0.02, 0.01, 0, 0.08),
                "ua_count": 1,
                "ip_count": rng.randint(1, 2),
                "account_age_days": _gauss(rng, 500, 200, 90),
                "downloads_per_day": _gauss(rng, 200, 80, 20),
                "likes_per_day": _gauss(rng, 0, 0, 0),
                "night_share": _gauss(rng, 0.35, 0.15, 0, 0.8),
                "api_share": _gauss(rng, 0.95, 0.04, 0.7, 1.0),
                "user_agent": "ci-runner-stable",
                "ip_subnet": "192.0.2.%d" % rng.randint(1, 40),
                "created_day": rng.randint(100, 700),
            }
        rec["account_id"] = "acct-%04d" % i
        rec["segment"] = segment
        records.append(rec)
    return records


def run(seed=SEED, n=N_ACCOUNTS):
    """Run the full detection pipeline. Returns the report dict."""
    records = generate_accounts(seed=seed, n=n)
    feat_rows = [features.extract_features(r) for r in records]
    vectors = [features.feature_vector(r) for r in records]
    labels = [1 if r["segment"] in BOT_SEGMENTS else 0 for r in records]
    segments = [r["segment"] for r in records]

    # Split: first 60% train, rest test (records are shuffled by segment
    # mix already, since generation order is random).
    split = int(len(records) * TRAIN_FRACTION)
    train_idx = list(range(split))
    test_idx = list(range(split, len(records)))

    # 1. Anomaly baseline fitted on the training split only.
    baseline = anomaly.fit_baseline([feat_rows[i] for i in train_idx])
    anomaly_scores = {}
    for i, row in enumerate(feat_rows):
        score, _ = anomaly.score_account(row, baseline)
        anomaly_scores[records[i]["account_id"]] = round(score, 3)

    # 2. Coordinated-activity clusters over all accounts.
    signals = [features.identity_signals(r) for r in records]
    clusters = clustering.find_clusters(signals)
    flagged_clusters = clustering.flag_clusters(clusters, anomaly_scores)

    # 3. Supervised classifier, threshold calibrated on train.
    model = clf.LogisticClassifier()
    model.fit([vectors[i] for i in train_idx], [labels[i] for i in train_idx])
    train_probas = model.predict_proba([vectors[i] for i in train_idx])
    threshold, _ = clf.calibrate_threshold(train_probas, [labels[i] for i in train_idx])
    test_probas = model.predict_proba([vectors[i] for i in test_idx])
    test_labels = [labels[i] for i in test_idx]
    test_segments = [segments[i] for i in test_idx]
    eval_result = evaluation.evaluate(test_probas, test_labels, test_segments, threshold)

    # 4. Per-account decisions on the test set.
    decisions = []
    for i, proba in zip(test_idx, test_probas):
        account_id = records[i]["account_id"]
        decisions.append({
            "account_id": account_id,
            "segment": records[i]["segment"],
            "label": labels[i],
            "probability": round(proba, 3),
            "anomaly_score": anomaly_scores[account_id],
            "flagged": proba >= threshold,
        })

    # 5. False-positive watch: legitimate automation flagged by mistake.
    legit_flagged = sum(
        1 for d in decisions if d["segment"] == "legit_automation" and d["flagged"]
    )
    legit_total = sum(1 for d in decisions if d["segment"] == "legit_automation")

    report = {
        "seed": seed,
        "n_accounts": len(records),
        "n_train": len(train_idx),
        "n_test": len(test_idx),
        "threshold": round(threshold, 3),
        "evaluation": eval_result,
        "flagged_clusters": flagged_clusters,
        "n_clusters_found": len(clusters),
        "false_positive_watch": {
            "legit_automation_flagged": legit_flagged,
            "legit_automation_total": legit_total,
        },
        "decisions": decisions,
    }
    return report, records


def store_results(db_path, records, report):
    """Persist per-account scores to SQLite for dashboard queries."""
    conn = sqlite3.connect(db_path)
    cur = conn.cursor()
    cur.execute("DROP TABLE IF EXISTS account_scores")
    cur.execute(
        "CREATE TABLE account_scores ("
        "account_id TEXT PRIMARY KEY, segment TEXT, label INTEGER, "
        "probability REAL, anomaly_score REAL, flagged INTEGER)"
    )
    for d in report["decisions"]:
        cur.execute(
            "INSERT INTO account_scores VALUES (?, ?, ?, ?, ?, ?)",
            (d["account_id"], d["segment"], d["label"], d["probability"],
             d["anomaly_score"], 1 if d["flagged"] else 0),
        )
    conn.commit()
    conn.close()


def dashboard_text(report):
    """Plain-text dashboard summary: what an on-call engineer sees."""
    ev = report["evaluation"]
    cm = ev["confusion_matrix"]
    lines = [
        "BOT DETECTION — DAILY SUMMARY",
        "Accounts scored: %d (train %d, test %d)"
        % (report["n_accounts"], report["n_train"], report["n_test"]),
        "Operating threshold: %.3f (F1-calibrated on train)" % report["threshold"],
        "",
        "Test set: precision %.3f | recall %.3f | F1 %.3f | ROC-AUC %.3f"
        % (ev["precision"], ev["recall"], ev["f1"], ev["roc_auc"]),
        "False-positive rate: %.3f (TP=%d FP=%d TN=%d FN=%d)"
        % (ev["false_positive_rate"], cm["tp"], cm["fp"], cm["tn"], cm["fn"]),
        "Legit automation wrongly flagged: %d of %d"
        % (report["false_positive_watch"]["legit_automation_flagged"],
           report["false_positive_watch"]["legit_automation_total"]),
        "",
        "Per-segment F1:",
    ]
    for segment, m in sorted(ev["per_segment"].items()):
        lines.append("  %-18s n=%-4d precision %.3f recall %.3f f1 %.3f (FP %d)"
                     % (segment, m["n"], m["precision"], m["recall"], m["f1"],
                        m["false_positives"]))
    lines.append("")
    lines.append("Coordinated clusters found: %d, flagged: %d"
                 % (report["n_clusters_found"], len(report["flagged_clusters"])))
    for c in report["flagged_clusters"][:5]:
        lines.append("  cluster size %d, mean anomaly %.3f, members: %s"
                     % (c["size"], c["mean_anomaly_score"],
                        ", ".join(c["members"][:6])))
    lines.append("")
    lines.append("Threshold sweep (test set):")
    for row in ev["threshold_sweep"]:
        lines.append("  t=%.1f precision %.3f recall %.3f f1 %.3f FPR %.3f flagged %d"
                     % (row["threshold"], row["precision"], row["recall"], row["f1"],
                        row["false_positive_rate"], row["flagged"]))
    return "\n".join(lines) + "\n"
