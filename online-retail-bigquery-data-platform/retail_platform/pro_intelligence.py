"""Pro Intelligence analytics layer (added Dec 14, 2026).

Built for the Home Depot Associate Data Scientist - Pro Intelligence
role (Req200350): advanced SQL, Python and Tableau/BI dashboards for a
Pro sales team, plus forecasting and predictive models (regression and
classification) that grow into end-to-end data science work.

Honesty note: all data is seeded synthetic data generated in this file.
No real Home Depot, Pro customer, sales-rep or order data is used.
SQLite stands in for BigQuery-style SQL locally, and the Tableau output
is a dashboard-ready spec plus CSV-ready rows, not a live Tableau
workbook or server publish. Models are standard-library implementations
so every number can be tested end to end.
"""
from __future__ import annotations

import math
import random
import sqlite3
import statistics
from collections import defaultdict

SEGMENTS = ("general_contractor", "remodeler", "property_manager", "specialty_trade")
CATEGORIES = ("lumber", "paint", "electrical", "plumbing", "tools", "appliances")
CHANNELS = ("pro_desk", "online", "managed_account")


# ------------------------------------------------------------------ data
def generate_pro_data(seed: int = 42) -> dict:
    """Seeded synthetic Pro customers, reps and 12 months of orders."""
    rng = random.Random(seed)
    reps = [{"rep_id": f"REP{i:02d}", "region": f"region_{i % 4}"}
            for i in range(24)]
    customers = []
    for i in range(240):
        segment = SEGMENTS[i % len(SEGMENTS)]
        customers.append({
            "customer_id": f"PRO{i:04d}",
            "segment": segment,
            "rep_id": reps[rng.randrange(len(reps))]["rep_id"],
            "tenure_months": rng.randint(1, 72),
            "base_monthly_spend": round(rng.uniform(800, 9000), 2),
        })
    orders = []
    order_id = 0
    for month in range(1, 13):
        seasonal = 1.0 + 0.18 * math.sin((month - 1) / 12 * 2 * math.pi)
        for cust in customers:
            # Repeat behaviour is driven by tenure and spend, so the
            # classifier below has a real signal to recover.
            p_order = min(0.78, 0.16 + cust["tenure_months"] / 220
                          + cust["base_monthly_spend"] / 42000)
            if rng.random() > p_order:
                continue
            for _ in range(rng.randint(1, 4)):
                order_id += 1
                amount = cust["base_monthly_spend"] * seasonal
                amount *= rng.uniform(0.25, 0.85)
                orders.append({
                    "order_id": f"ORD{order_id:06d}",
                    "customer_id": cust["customer_id"],
                    "rep_id": cust["rep_id"],
                    "month": month,
                    "category": rng.choice(CATEGORIES),
                    "channel": rng.choice(CHANNELS),
                    "amount": round(amount, 2),
                })
    # Planted defects: duplicate id, negative amount, orphan customer.
    orders.append(dict(orders[0]))
    bad = dict(orders[1]); bad["order_id"] = "ORDBAD01"; bad["amount"] = -50.0
    orders.append(bad)
    orphan = dict(orders[2]); orphan["order_id"] = "ORDBAD02"
    orphan["customer_id"] = "PRO9999"
    orders.append(orphan)
    return {"reps": reps, "customers": customers, "orders": orders}


def validate_orders(data: dict) -> tuple[list[dict], list[dict]]:
    """Split orders into valid rows and a named-reason quarantine."""
    known = {c["customer_id"] for c in data["customers"]}
    seen: set[str] = set()
    valid, quarantined = [], []
    for order in data["orders"]:
        reason = None
        if order["order_id"] in seen:
            reason = "duplicate_order_id"
        elif order["amount"] <= 0:
            reason = "non_positive_amount"
        elif order["customer_id"] not in known:
            reason = "orphan_customer"
        elif not 1 <= order["month"] <= 12:
            reason = "month_out_of_range"
        seen.add(order["order_id"])
        if reason:
            quarantined.append({**order, "reason": reason})
        else:
            valid.append(order)
    return valid, quarantined


# ------------------------------------------------------------------- SQL
def load_sqlite(data: dict, valid_orders: list[dict]) -> sqlite3.Connection:
    """Load validated rows into SQLite (the local BigQuery stand-in)."""
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript(
        """
        CREATE TABLE customers (
            customer_id TEXT PRIMARY KEY, segment TEXT, rep_id TEXT,
            tenure_months INTEGER, base_monthly_spend REAL);
        CREATE TABLE orders (
            order_id TEXT PRIMARY KEY, customer_id TEXT, rep_id TEXT,
            month INTEGER, category TEXT, channel TEXT, amount REAL);
        """
    )
    conn.executemany(
        "INSERT INTO customers VALUES (:customer_id,:segment,:rep_id,"
        ":tenure_months,:base_monthly_spend)", data["customers"])
    conn.executemany(
        "INSERT INTO orders VALUES (:order_id,:customer_id,:rep_id,"
        ":month,:category,:channel,:amount)", valid_orders)
    return conn


def monthly_kpis(conn: sqlite3.Connection) -> list[dict]:
    """Advanced-SQL monthly KPIs with LAG month-over-month growth."""
    rows = conn.execute(
        """
        WITH monthly AS (
            SELECT month,
                   COUNT(*) AS orders,
                   COUNT(DISTINCT customer_id) AS active_customers,
                   ROUND(SUM(amount), 2) AS sales,
                   ROUND(AVG(amount), 2) AS avg_ticket
            FROM orders GROUP BY month
        )
        SELECT month, orders, active_customers, sales, avg_ticket,
               ROUND(100.0 * (sales - LAG(sales) OVER (ORDER BY month))
                     / LAG(sales) OVER (ORDER BY month), 2) AS sales_growth_pct
        FROM monthly ORDER BY month
        """
    ).fetchall()
    return [dict(r) for r in rows]


def segment_kpis(conn: sqlite3.Connection) -> list[dict]:
    rows = conn.execute(
        """
        SELECT c.segment,
               COUNT(DISTINCT c.customer_id) AS customers,
               COUNT(o.order_id) AS orders,
               ROUND(SUM(o.amount), 2) AS sales,
               ROUND(SUM(o.amount) / COUNT(DISTINCT c.customer_id), 2)
                   AS sales_per_customer
        FROM customers c JOIN orders o ON o.customer_id = c.customer_id
        GROUP BY c.segment ORDER BY sales DESC
        """
    ).fetchall()
    return [dict(r) for r in rows]


def rep_scorecard(conn: sqlite3.Connection, limit: int = 10) -> list[dict]:
    rows = conn.execute(
        """
        SELECT rep_id,
               COUNT(DISTINCT customer_id) AS active_customers,
               COUNT(*) AS orders,
               ROUND(SUM(amount), 2) AS sales,
               ROUND(AVG(amount), 2) AS avg_ticket
        FROM orders GROUP BY rep_id ORDER BY sales DESC LIMIT ?
        """, (limit,)).fetchall()
    return [dict(r) for r in rows]


def reconcile_sales(conn: sqlite3.Connection, valid_orders: list[dict]) -> dict:
    """Python total must match the SQL total, or the run is untrusted."""
    sql_total = conn.execute("SELECT ROUND(SUM(amount),2) FROM orders").fetchone()[0]
    py_total = round(sum(o["amount"] for o in valid_orders), 2)
    return {"sql_total": sql_total, "python_total": py_total,
            "match": abs(sql_total - py_total) <= 0.01}


# ------------------------------------------------------------- dashboard
def tableau_dashboard_spec(monthly: list[dict], segments: list[dict]) -> dict:
    """Tableau-ready dashboard spec plus CSV-ready rows.

    This is the governed spec a Tableau workbook would be built from:
    named calculated fields, sheets and filters, validated against the
    KPI rows. It does not drive Tableau or Tableau Server.
    """
    if not monthly or not segments:
        raise ValueError("dashboard needs monthly and segment KPI rows")
    return {
        "workbook": "Pro Intelligence Sales Dashboard",
        "data_source": "pro_orders_validated",
        "calculated_fields": {
            "Sales Growth %": "100 * (SUM([Sales]) - LOOKUP(SUM([Sales]),-1))"
                              " / LOOKUP(SUM([Sales]),-1)",
            "Avg Ticket": "SUM([Sales]) / SUM([Orders])",
            "Sales per Customer": "SUM([Sales]) / COUNTD([Customer ID])",
        },
        "sheets": ["Monthly sales trend", "Sales by segment",
                   "Rep scorecard", "Category mix"],
        "filters": ["month", "segment", "channel", "category"],
        "monthly_rows": monthly,
        "segment_rows": segments,
    }


# ---------------------------------------------------------------- models
def forecast_monthly_sales(monthly: list[dict], holdout_months: int = 3) -> dict:
    """OLS trend forecast of monthly sales, scored on a holdout."""
    if len(monthly) < holdout_months + 6:
        raise ValueError("need at least 6 training months plus the holdout")
    train, holdout = monthly[:-holdout_months], monthly[-holdout_months:]
    xs = [r["month"] for r in train]
    ys = [r["sales"] for r in train]
    mx, my = statistics.fmean(xs), statistics.fmean(ys)
    denom = sum((x - mx) ** 2 for x in xs)
    slope = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / denom
    intercept = my - slope * mx
    preds = [max(0.0, intercept + slope * r["month"]) for r in holdout]
    actual = [r["sales"] for r in holdout]
    mae = statistics.fmean(abs(p - a) for p, a in zip(preds, actual))
    naive_mae = statistics.fmean(abs(train[-1]["sales"] - a) for a in actual)
    return {
        "slope_per_month": round(slope, 2),
        "holdout_months": holdout_months,
        "mae": round(mae, 2),
        "naive_mae": round(naive_mae, 2),
        "beats_naive": mae < naive_mae,
        "next_month_forecast": round(
            max(0.0, intercept + slope * (monthly[-1]["month"] + 1)), 2),
    }


def customer_features(data: dict, valid_orders: list[dict],
                      through_month: int = 9) -> list[dict]:
    """Per-customer features from months 1..through_month.

    Label: ordered again in the remaining months (repeat buyer).
    Features use only the training window, so there is no label leakage.
    """
    by_customer: dict[str, list[dict]] = defaultdict(list)
    for order in valid_orders:
        by_customer[order["customer_id"]].append(order)
    rows = []
    for cust in data["customers"]:
        orders = by_customer.get(cust["customer_id"], [])
        early = [o for o in orders if o["month"] <= through_month]
        late = [o for o in orders if o["month"] > through_month]
        rows.append({
            "customer_id": cust["customer_id"],
            "rep_id": cust["rep_id"],
            "segment": cust["segment"],
            "tenure_months": cust["tenure_months"],
            "orders_early": len(early),
            "spend_early": round(sum(o["amount"] for o in early), 2),
            "categories_early": len({o["category"] for o in early}),
            "last_month_early": max((o["month"] for o in early), default=0),
            "repeat_buyer": 1 if late else 0,
        })
    return rows


def _sigmoid(z: float) -> float:
    return 1.0 / (1.0 + math.exp(-max(-30.0, min(30.0, z))))


class RepeatBuyerClassifier:
    """Logistic regression from scratch (gradient descent, standardized)."""

    FEATURES = ("tenure_months", "orders_early", "spend_early",
                "categories_early", "last_month_early")

    def __init__(self, epochs: int = 1000, lr: float = 0.3) -> None:
        self.epochs, self.lr = epochs, lr
        self.weights: list[float] = []
        self.bias = 0.0
        self.means: list[float] = []
        self.stds: list[float] = []

    def _matrix(self, rows: list[dict], fit_scaler: bool) -> list[list[float]]:
        raw = [[float(r[f]) for f in self.FEATURES] for r in rows]
        if fit_scaler:
            cols = list(zip(*raw))
            self.means = [statistics.fmean(c) for c in cols]
            self.stds = [statistics.pstdev(c) or 1.0 for c in cols]
        return [[(v - self.means[j]) / self.stds[j]
                 for j, v in enumerate(row)] for row in raw]

    def fit(self, rows: list[dict]) -> "RepeatBuyerClassifier":
        if len(rows) < 20:
            raise ValueError("need at least 20 customers to fit")
        x = self._matrix(rows, fit_scaler=True)
        y = [r["repeat_buyer"] for r in rows]
        self.weights = [0.0] * len(self.FEATURES)
        self.bias = 0.0
        for _ in range(self.epochs):
            grad_w = [0.0] * len(self.FEATURES)
            grad_b = 0.0
            for xi, yi in zip(x, y):
                err = _sigmoid(sum(w * v for w, v in zip(self.weights, xi))
                               + self.bias) - yi
                for j in range(len(self.FEATURES)):
                    grad_w[j] += err * xi[j]
                grad_b += err
            n = len(rows)
            self.weights = [w - self.lr * g / n
                            for w, g in zip(self.weights, grad_w)]
            self.bias -= self.lr * grad_b / n
        return self

    def predict_proba(self, rows: list[dict]) -> list[float]:
        x = self._matrix(rows, fit_scaler=False)
        return [_sigmoid(sum(w * v for w, v in zip(self.weights, xi))
                         + self.bias) for xi in x]

    def score(self, rows: list[dict]) -> dict:
        probs = self.predict_proba(rows)
        y = [r["repeat_buyer"] for r in rows]
        accuracy = statistics.fmean(
            1.0 if (p >= 0.5) == bool(yi) else 0.0
            for p, yi in zip(probs, y))
        # Rank AUC: probability a random positive outranks a negative.
        pos = [p for p, yi in zip(probs, y) if yi]
        neg = [p for p, yi in zip(probs, y) if not yi]
        if not pos or not neg:
            auc = 0.5
        else:
            wins = sum(1.0 if a > b else 0.5 if a == b else 0.0
                       for a in pos for b in neg)
            auc = wins / (len(pos) * len(neg))
        return {"accuracy": round(accuracy, 4), "auc": round(auc, 4),
                "customers": len(rows), "repeat_rate": round(
                    statistics.fmean(y), 4)}


def rep_action_queue(rows: list[dict], probs: list[float],
                     capacity_per_rep: int = 5) -> list[dict]:
    """Prescriptive next step: rank each rep's customers by expected value.

    Expected value = repeat probability x average early order value.
    Capacity caps how many customers each rep is asked to work.
    """
    if len(rows) != len(probs):
        raise ValueError("rows and probs must align")
    if capacity_per_rep < 1:
        raise ValueError("capacity_per_rep must be positive")
    scored = []
    for row, prob in zip(rows, probs):
        avg_order = (row["spend_early"] / row["orders_early"]
                     if row["orders_early"] else 0.0)
        scored.append({
            "customer_id": row["customer_id"], "rep_id": row["rep_id"],
            "segment": row["segment"],
            "repeat_probability": round(prob, 4),
            "expected_value": round(prob * avg_order, 2),
        })
    by_rep: dict[str, list[dict]] = defaultdict(list)
    for item in scored:
        by_rep[item["rep_id"]].append(item)
    queue = []
    for rep_id in sorted(by_rep):
        ranked = sorted(by_rep[rep_id],
                        key=lambda r: r["expected_value"], reverse=True)
        queue.extend(ranked[:capacity_per_rep])
    return queue


def seeded_demo() -> dict:
    """Deterministic end-to-end Pro Intelligence demo."""
    data = generate_pro_data()
    valid, quarantined = validate_orders(data)
    conn = load_sqlite(data, valid)
    monthly = monthly_kpis(conn)
    segments = segment_kpis(conn)
    dashboard = tableau_dashboard_spec(monthly, segments)
    forecast = forecast_monthly_sales(monthly)
    features = customer_features(data, valid)
    train = [r for i, r in enumerate(features) if i % 4 != 0]
    test = [r for i, r in enumerate(features) if i % 4 == 0]
    classifier = RepeatBuyerClassifier().fit(train)
    score = classifier.score(test)
    queue = rep_action_queue(features, classifier.predict_proba(features))
    return {
        "customers": len(data["customers"]),
        "reps": len(data["reps"]),
        "valid_orders": len(valid),
        "quarantined": len(quarantined),
        "quarantine_reasons": sorted({q["reason"] for q in quarantined}),
        "reconciliation": reconcile_sales(conn, valid),
        "months": len(monthly),
        "top_segment": segments[0]["segment"],
        "dashboard_sheets": dashboard["sheets"],
        "forecast": forecast,
        "classifier": score,
        "action_queue_size": len(queue),
        "top_action": queue[0] if queue else None,
    }


if __name__ == "__main__":
    print(seeded_demo())
