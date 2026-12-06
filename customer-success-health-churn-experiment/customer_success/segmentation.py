"""Customer segmentation and behaviour-driver analysis for a Customer
Analytics team (added Dec 6, 2026 for the Lowe's Analyst, Customer
Analytics posting, JR-02711852).

The JD asks for three things this project did not yet cover directly:
  * customer segments built with supervised AND unsupervised classification
    models (logistic regression already existed; k-means and a decision
    tree are added here),
  * drivers of customer behaviour identified with descriptive models
    (an OLS regression on NPS, reported as standardised coefficients),
  * segment-level summaries a team can put in an executive brief.

Standard library only, like the rest of the project. All data is the same
seeded synthetic customer set from ``customer_success.data``; nothing here
is real customer data and no real Lowe's data is claimed.
"""
import math
import random

SEGMENT_FEATURES = (
    "features_adopted",
    "weekly_logins",
    "tickets_90d",
    "nps",
    "months_on_platform",
    "time_to_value_days",
)

SEGMENT_NAMES_BY_RETENTION = ("Loyal core", "Steady base", "Watch list", "At-risk")


def _standardize(rows):
    cols = list(zip(*rows))
    means = [sum(c) / len(c) for c in cols]
    sds = [
        (sum((v - m) ** 2 for v in c) / len(c)) ** 0.5 or 1.0
        for c, m in zip(cols, means)
    ]
    scaled = [[(v - m) / s for v, m, s in zip(r, means, sds)] for r in rows]
    return scaled, means, sds


def _euclid2(a, b):
    return sum((x - y) ** 2 for x, y in zip(a, b))


def kmeans(rows, k=4, seed=20261206, max_iter=100):
    """k-means from scratch (k-means++ seeding, Lloyd iterations).

    Returns (assignments, centroids, means, sds): assignments is one cluster
    index per row, centroids are in the original feature scale.
    Deterministic for a fixed seed. Empty clusters are re-seeded to the
    point farthest from its assigned centroid so every cluster stays live.
    """
    scaled, means, sds = _standardize(rows)
    rng = random.Random(seed)
    n = len(scaled)
    centroids = [list(scaled[rng.randrange(n)])]
    while len(centroids) < k:
        dists = [min(_euclid2(x, c) for c in centroids) for x in scaled]
        total = sum(dists)
        pick = rng.random() * total
        running = 0.0
        for x, d in zip(scaled, dists):
            running += d
            if running >= pick:
                centroids.append(list(x))
                break
        else:
            centroids.append(list(scaled[rng.randrange(n)]))
    assignments = [0] * n
    for _ in range(max_iter):
        new_assign = [
            min(range(k), key=lambda j: _euclid2(x, centroids[j])) for x in scaled
        ]
        changed = new_assign != assignments
        assignments = new_assign
        for j in range(k):
            members = [x for x, a in zip(scaled, assignments) if a == j]
            if members:
                centroids[j] = [sum(col) / len(members) for col in zip(*members)]
            else:  # empty cluster: re-seed to the worst-served point
                worst = max(
                    range(n), key=lambda i: _euclid2(scaled[i], centroids[assignments[i]])
                )
                centroids[j] = list(scaled[worst])
        if not changed:
            break
    centroids_raw = [
        [c * s + m for c, m, s in zip(cent, means, sds)] for cent in centroids
    ]
    return assignments, centroids_raw, means, sds


def segment_profiles(customers, assignments, k=4):
    """Per-segment profile: size, feature means, retention, churn, mean NPS."""
    profiles = []
    for j in range(k):
        rows = [c for c, a in zip(customers, assignments) if a == j]
        if not rows:
            profiles.append({"segment": j, "size": 0, "share": 0.0})
            continue
        retained = sum(1 for c in rows if c["retained"])
        profiles.append(
            {
                "segment": j,
                "size": len(rows),
                "share": round(len(rows) / len(customers), 4),
                "retention_rate": round(retained / len(rows), 4),
                "churn_rate": round(1 - retained / len(rows), 4),
                "mean_nps": round(sum(c["nps"] for c in rows) / len(rows), 2),
                "mean_features_adopted": round(
                    sum(c["features_adopted"] for c in rows) / len(rows), 2
                ),
                "mean_weekly_logins": round(
                    sum(c["weekly_logins"] for c in rows) / len(rows), 2
                ),
                "mean_tickets_90d": round(
                    sum(c["tickets_90d"] for c in rows) / len(rows), 2
                ),
                "mean_time_to_value_days": round(
                    sum(c["time_to_value_days"] for c in rows) / len(rows), 2
                ),
            }
        )
    return profiles


def segment_summary(customers, assignments, k=4):
    """Executive-ready segment table: names assigned by retention rank.

    The highest-retention segment is the "Loyal core", the lowest the
    "At-risk" segment; names are data-driven, not hard-coded to a cluster id.
    """
    profiles = segment_profiles(customers, assignments, k)
    ranked = sorted(
        [p for p in profiles if p["size"] > 0],
        key=lambda p: p["retention_rate"],
        reverse=True,
    )
    names = {}
    for rank, p in enumerate(ranked):
        names[p["segment"]] = SEGMENT_NAMES_BY_RETENTION[
            min(rank, len(SEGMENT_NAMES_BY_RETENTION) - 1)
        ]
    for p in profiles:
        p["name"] = names.get(p["segment"], "Empty")
    return profiles


# --- Decision tree (supervised classification) from scratch ---


def _gini(labels):
    n = len(labels)
    if n == 0:
        return 0.0
    p1 = sum(labels) / n
    return 1.0 - p1 * p1 - (1 - p1) * (1 - p1)


def _best_split(rows, labels, feature_names):
    """Best (feature, threshold, gain) split by Gini impurity reduction."""
    base = _gini(labels)
    n = len(labels)
    best = None
    for f in range(len(rows[0])):
        values = sorted(set(r[f] for r in rows))
        thresholds = [(a + b) / 2.0 for a, b in zip(values, values[1:])]
        for t in thresholds:
            left = [y for r, y in zip(rows, labels) if r[f] <= t]
            right = [y for r, y in zip(rows, labels) if r[f] > t]
            if not left or not right:
                continue
            gain = base - (len(left) / n) * _gini(left) - (len(right) / n) * _gini(right)
            if best is None or gain > best[2]:
                best = (f, t, gain)
    return best


def _fit_node(rows, labels, feature_names, depth, max_depth, min_leaf, importance):
    n = len(labels)
    pos = sum(labels)
    node = {"n": n, "p_churn": round(pos / n, 4) if n else 0.0}
    if depth >= max_depth or n < 2 * min_leaf or pos in (0, n):
        node["leaf"] = True
        return node
    split = _best_split(rows, labels, feature_names)
    if split is None or split[2] <= 0:
        node["leaf"] = True
        return node
    f, t, gain = split
    left_rows, left_y, right_rows, right_y = [], [], [], []
    for r, y in zip(rows, labels):
        if r[f] <= t:
            left_rows.append(r)
            left_y.append(y)
        else:
            right_rows.append(r)
            right_y.append(y)
    if len(left_y) < min_leaf or len(right_y) < min_leaf:
        node["leaf"] = True
        return node
    importance[feature_names[f]] = importance.get(feature_names[f], 0.0) + gain * n
    node.update({"leaf": False, "feature": feature_names[f], "threshold": round(t, 4)})
    node["left"] = _fit_node(
        left_rows, left_y, feature_names, depth + 1, max_depth, min_leaf, importance
    )
    node["right"] = _fit_node(
        right_rows, right_y, feature_names, depth + 1, max_depth, min_leaf, importance
    )
    return node


def fit_decision_tree(rows, labels, feature_names, max_depth=3, min_leaf=50):
    """Depth-limited decision tree predicting churn (1 = churned).

    Returns (tree, feature_importance): importance is total Gini gain per
    feature, normalised to sum to 1.
    """
    importance = {}
    tree = _fit_node(rows, labels, feature_names, 0, max_depth, min_leaf, importance)
    total = sum(importance.values()) or 1.0
    importance = {k: round(v / total, 4) for k, v in importance.items()}
    return tree, importance


def _tree_predict_one(node, row, feature_names):
    while not node.get("leaf", True):
        idx = feature_names.index(node["feature"])
        node = node["left"] if row[idx] <= node["threshold"] else node["right"]
    return node["p_churn"]


def tree_predict_proba(tree, rows, feature_names):
    return [_tree_predict_one(tree, r, feature_names) for r in rows]


def tree_depth(node):
    if node.get("leaf", True):
        return 0
    return 1 + max(tree_depth(node["left"]), tree_depth(node["right"]))


# --- Descriptive OLS regression: drivers of customer behaviour ---


def _solve(A, b):
    """Gaussian elimination with partial pivoting (small dense system)."""
    n = len(A)
    M = [row[:] + [b[i]] for i, row in enumerate(A)]
    for col in range(n):
        piv = max(range(col, n), key=lambda r: abs(M[r][col]))
        if abs(M[piv][col]) < 1e-12:
            raise ValueError("singular design matrix")
        M[col], M[piv] = M[piv], M[col]
        for r in range(col + 1, n):
            factor = M[r][col] / M[col][col]
            for c in range(col, n + 1):
                M[r][c] -= factor * M[col][c]
    x = [0.0] * n
    for i in range(n - 1, -1, -1):
        x[i] = (M[i][n] - sum(M[i][j] * x[j] for j in range(i + 1, n))) / M[i][i]
    return x


def fit_ols(rows, target, feature_names):
    """OLS with intercept; returns coefficients, standardised coefficients, R².

    Standardised coefficients are the descriptive "driver" read: how many
    standard deviations the outcome moves per standard deviation of the
    feature, so drivers are comparable across features on different scales.
    A tiny ridge (1e-8) keeps the normal equations solvable.
    """
    scaled, means, sds = _standardize(rows)
    n = len(rows)
    p = len(rows[0])
    X = [[1.0] + r for r in scaled]
    XtX = [[sum(X[i][a] * X[i][b] for i in range(n)) for b in range(p + 1)] for a in range(p + 1)]
    for i in range(p + 1):
        XtX[i][i] += 1e-8
    Xty = [sum(X[i][a] * target[i] for i in range(n)) for a in range(p + 1)]
    beta = _solve(XtX, Xty)
    preds = [sum(b * x for b, x in zip(beta, row)) for row in X]
    mean_y = sum(target) / n
    ss_tot = sum((y - mean_y) ** 2 for y in target)
    ss_res = sum((y - pr) ** 2 for y, pr in zip(target, preds))
    r2 = 1.0 - ss_res / ss_tot if ss_tot else 0.0
    # Standardised coefficients: beta on standardised features, rescaled so
    # a 1-SD move in the feature is compared against the SD of the target.
    sd_y = (ss_tot / n) ** 0.5 or 1.0
    std_beta = {feature_names[j]: round(beta[j + 1] / sd_y, 4) for j in range(p)}
    return {
        "intercept": round(beta[0], 4),
        "coefficients": {feature_names[j]: round(beta[j + 1], 4) for j in range(p)},
        "standardised_coefficients": std_beta,
        "r_squared": round(r2, 4),
        "drivers_ranked": sorted(std_beta.items(), key=lambda kv: -abs(kv[1])),
    }


def feature_rows(customers, feature_names=SEGMENT_FEATURES):
    """Feature matrix for segmentation / driver models (no leakage columns)."""
    return [[c[f] for f in feature_names] for c in customers]
