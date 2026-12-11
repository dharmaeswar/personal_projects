"""Wealth Management quant analytics: segmentation, money movements,
statistical / causal checks, and AI use-case prioritisation.

Added Dec 11, 2026 for a Quant Analytics Associate - Wealth Management
role (segmentation, financial products, money movements; statistical
methods and causal inference; AI / agentic AI use cases; SQL + Python).

All data is synthetic and seeded. No real clients, accounts, advisors,
balances or flows are used, and nothing here claims affiliation with
JPMorganChase or any real company. Causal and statistical outputs are
illustrative checks on invented data, not findings about any real book.
"""

import math
import random
import sqlite3

PRODUCTS = ("managed", "mutual_fund", "etf", "banking", "lending")
SEGMENTS = ("Emerging Affluent", "Affluent", "High Net Worth", "Ultra High Net Worth")


def build_wealth_book(seed=210805684, n_clients=240):
    """Seeded synthetic wealth clients + monthly money movements."""
    rng = random.Random(seed)
    clients = []
    for i in range(n_clients):
        assets = round(rng.lognormvariate(12.6, 1.15), 2)  # ~$0.3m median
        engagement = round(min(1.0, max(0.0, rng.betavariate(2.2, 2.0))), 4)
        tenure = rng.randint(1, 20)
        digital = round(min(1.0, max(0.0, rng.betavariate(3.0, 1.8))), 4)
        treated = 1 if i % 2 == 0 else 0  # advisor-outreach pilot arm
        clients.append({
            "client_id": f"W{i:04d}", "assets": assets,
            "engagement": engagement, "tenure_years": tenure,
            "digital_share": digital, "treated": treated,
        })
    movements = []
    for c in clients:
        for month in ("2026-09", "2026-10", "2026-11", "2026-12"):
            for product in PRODUCTS:
                base = c["assets"] * rng.uniform(0.001, 0.012)
                # Treated clients get a small synthetic post-period lift.
                lift = 1.18 if (c["treated"] and month in ("2026-11", "2026-12")) else 1.0
                inflow = round(base * lift * rng.uniform(0.6, 1.4), 2)
                outflow = round(base * rng.uniform(0.3, 1.1), 2)
                movements.append({
                    "client_id": c["client_id"], "month": month,
                    "product": product, "inflow": inflow, "outflow": outflow,
                    "net_flow": round(inflow - outflow, 2),
                })
    return clients, movements


def segment_client(client):
    """Rule-based wealth segmentation on assets + engagement."""
    a, e = client["assets"], client["engagement"]
    if a >= 10_000_000:
        return "Ultra High Net Worth"
    if a >= 1_000_000:
        return "High Net Worth" if e >= 0.35 else "Affluent"
    if a >= 250_000:
        return "Affluent"
    return "Emerging Affluent"


def segmentation_summary(clients):
    out = {}
    for c in clients:
        s = segment_client(c)
        row = out.setdefault(s, {"segment": s, "clients": 0, "assets": 0.0})
        row["clients"] += 1
        row["assets"] += c["assets"]
    total = sum(r["assets"] for r in out.values()) or 1.0
    for r in out.values():
        r["assets"] = round(r["assets"], 2)
        r["asset_share_pct"] = round(r["assets"] / total * 100, 2)
        r["avg_assets"] = round(r["assets"] / r["clients"], 2)
    return [out[s] for s in SEGMENTS if s in out]


def money_movements(movements):
    """Net flows by financial product (inflows - outflows)."""
    out = {}
    for m in movements:
        r = out.setdefault(m["product"], {"product": m["product"],
                                          "inflow": 0.0, "outflow": 0.0,
                                          "net_flow": 0.0, "rows": 0})
        r["inflow"] += m["inflow"]; r["outflow"] += m["outflow"]
        r["net_flow"] += m["net_flow"]; r["rows"] += 1
    for r in out.values():
        for k in ("inflow", "outflow", "net_flow"):
            r[k] = round(r[k], 2)
    return [out[p] for p in PRODUCTS if p in out]


def sql_cross_check(clients, movements):
    """Assemble in SQLite with SQL; Python totals must match SQL exactly."""
    con = sqlite3.connect(":memory:")
    con.execute("CREATE TABLE clients (client_id TEXT, assets REAL, segment TEXT)")
    con.execute("CREATE TABLE movements (client_id TEXT, month TEXT, "
                "product TEXT, inflow REAL, outflow REAL, net_flow REAL)")
    con.executemany("INSERT INTO clients VALUES (?,?,?)",
                    [(c["client_id"], c["assets"], segment_client(c)) for c in clients])
    con.executemany("INSERT INTO movements VALUES (?,?,?,?,?,?)",
                    [(m["client_id"], m["month"], m["product"], m["inflow"],
                      m["outflow"], m["net_flow"]) for m in movements])
    sql_net = con.execute("SELECT product, ROUND(SUM(net_flow),2) FROM movements "
                          "GROUP BY product").fetchall()
    py_net = {r["product"]: r["net_flow"] for r in money_movements(movements)}
    mismatches = [p for p, v in sql_net if abs(py_net.get(p, 0) - v) > 0.05]
    sql_seg = dict(con.execute("SELECT segment, COUNT(*) FROM clients "
                               "GROUP BY segment").fetchall())
    con.close()
    return {"mismatches": mismatches, "sql_segment_counts": sql_seg}


def welch_t(a, b):
    """Welch two-sample t statistic and Cohen's d (no scipy needed)."""
    if len(a) < 2 or len(b) < 2:
        return {"t": None, "cohens_d": None, "n_a": len(a), "n_b": len(b)}
    ma, mb = sum(a) / len(a), sum(b) / len(b)
    va = sum((x - ma) ** 2 for x in a) / (len(a) - 1)
    vb = sum((x - mb) ** 2 for x in b) / (len(b) - 1)
    denom = math.sqrt(va / len(a) + vb / len(b))
    t = (ma - mb) / denom if denom else None
    pooled = math.sqrt(((len(a) - 1) * va + (len(b) - 1) * vb) / (len(a) + len(b) - 2))
    d = (ma - mb) / pooled if pooled else None
    return {"t": round(t, 4) if t is not None else None,
            "cohens_d": round(d, 4) if d is not None else None,
            "mean_a": round(ma, 2), "mean_b": round(mb, 2),
            "n_a": len(a), "n_b": len(b)}


def diff_in_diff(clients, movements, pre=("2026-09", "2026-10"),
                 post=("2026-11", "2026-12")):
    """Difference-in-differences estimate of the outreach pilot on net flow
    per client-month. Illustrative only: parallel trends is assumed, not
    tested, on this synthetic data."""
    treated = {c["client_id"]: c["treated"] for c in clients}
    cells = {(1, "pre"): [], (1, "post"): [], (0, "pre"): [], (0, "post"): []}
    per = {}
    for m in movements:
        period = "pre" if m["month"] in pre else "post" if m["month"] in post else None
        if period is None:
            continue
        key = (m["client_id"], period)
        per[key] = per.get(key, 0.0) + m["net_flow"]
    for (cid, period), val in per.items():
        cells[(treated[cid], period)].append(val)
    means = {k: (sum(v) / len(v) if v else 0.0) for k, v in cells.items()}
    did = (means[(1, "post")] - means[(1, "pre")]) - \
          (means[(0, "post")] - means[(0, "pre")])
    return {"did_estimate": round(did, 2),
            "treated_change": round(means[(1, "post")] - means[(1, "pre")], 2),
            "control_change": round(means[(0, "post")] - means[(0, "pre")], 2),
            "cell_means": {f"{'treated' if k[0] else 'control'}_{k[1]}": round(v, 2)
                           for k, v in means.items()}}


def vif(features):
    """Variance inflation factors via R^2 of each feature on the others
    (ordinary least squares with a tiny Gauss-Jordan solver)."""
    names = list(features)
    out = {}
    for name in names:
        y = features[name]
        others = [n for n in names if n != name]
        if not others:
            out[name] = 1.0; continue
        X = [[1.0] + [features[o][i] for o in others] for i in range(len(y))]
        beta = _ols(X, y, ridge=1e-6)
        if beta is None:
            # Singular design = perfect collinearity.
            out[name] = float("inf"); continue
        ybar = sum(y) / len(y)
        ss_tot = sum((v - ybar) ** 2 for v in y)
        ss_res = sum((y[i] - sum(b * x for b, x in zip(beta, X[i]))) ** 2
                     for i in range(len(y)))
        r2 = 1 - ss_res / ss_tot if ss_tot else 0.0
        out[name] = round(1.0 / (1.0 - r2), 4) if r2 < 0.9999 else float("inf")
    return out


def _ols(X, y, ridge=0.0):
    n = len(X[0])
    A = [[sum(X[k][i] * X[k][j] for k in range(len(X))) + (ridge if i == j and i > 0 else 0.0) for j in range(n)]
         + [sum(X[k][i] * y[k] for k in range(len(X)))] for i in range(n)]
    for col in range(n):
        piv = max(range(col, n), key=lambda r: abs(A[r][col]))
        if abs(A[piv][col]) < 1e-12:
            return None
        A[col], A[piv] = A[piv], A[col]
        for r in range(n):
            if r != col:
                f = A[r][col] / A[col][col]
                A[r] = [v - f * w for v, w in zip(A[r], A[col])]
    return [A[i][n] / A[i][i] for i in range(n)]


def ridge_regression(X, y, lam=1.0):
    """Ridge regression (intercept unpenalised) for net-flow drivers."""
    n = len(X[0]) + 1
    Xd = [[1.0] + list(row) for row in X]
    A = [[sum(Xd[k][i] * Xd[k][j] for k in range(len(Xd)))
          + (lam if i == j and i > 0 else 0.0) for j in range(n)]
         + [sum(Xd[k][i] * y[k] for k in range(len(Xd)))] for i in range(n)]
    # Reuse Gauss-Jordan on the augmented normal equations.
    for col in range(n):
        piv = max(range(col, n), key=lambda r: abs(A[r][col]))
        if abs(A[piv][col]) < 1e-12:
            return None
        A[col], A[piv] = A[piv], A[col]
        for r in range(n):
            if r != col:
                f = A[r][col] / A[col][col]
                A[r] = [v - f * w for v, w in zip(A[r], A[col])]
    return [round(A[i][n] / A[i][i], 6) for i in range(n)]


def lookalike_scores(clients, seed_segment="High Net Worth"):
    """Cosine look-alike score of every client to the seed segment centroid
    on standardised assets / engagement / tenure / digital share."""
    def vec(c):
        return [math.log10(max(c["assets"], 1.0)), c["engagement"] * 3,
                c["tenure_years"] / 5.0, c["digital_share"] * 3]
    seeds = [vec(c) for c in clients if segment_client(c) == seed_segment]
    if not seeds:
        return []
    centroid = [sum(v[i] for v in seeds) / len(seeds) for i in range(4)]
    cn = math.sqrt(sum(x * x for x in centroid)) or 1.0
    out = []
    for c in clients:
        v = vec(c)
        vn = math.sqrt(sum(x * x for x in v)) or 1.0
        score = sum(a * b for a, b in zip(v, centroid)) / (vn * cn)
        out.append({"client_id": c["client_id"], "segment": segment_client(c),
                    "lookalike_score": round(score, 4)})
    return sorted(out, key=lambda r: -r["lookalike_score"])


AI_USE_CASES = [
    {"name": "Advisor next-best-action briefs", "value": 9, "effort": 4, "risk": 3},
    {"name": "Money-movement anomaly alerts", "value": 8, "effort": 3, "risk": 2},
    {"name": "Segmentation look-alike expansion", "value": 7, "effort": 3, "risk": 2},
    {"name": "Client journey drop-off summariser", "value": 6, "effort": 5, "risk": 4},
    {"name": "Agentic SQL assembly for analysts", "value": 8, "effort": 6, "risk": 5},
]


def rank_ai_use_cases(cases=AI_USE_CASES):
    """Value / (effort + risk) prioritisation for AI use cases."""
    ranked = []
    for c in cases:
        score = round(c["value"] / (c["effort"] + c["risk"]), 4)
        ranked.append({**c, "priority_score": score})
    return sorted(ranked, key=lambda r: -r["priority_score"])


def run_wealth_analytics():
    clients, movements = build_wealth_book()
    treated_net = [m["net_flow"] for m in movements
                   if m["client_id"] in {c["client_id"] for c in clients if c["treated"]}]
    control_net = [m["net_flow"] for m in movements
                   if m["client_id"] not in {c["client_id"] for c in clients if c["treated"]}]
    features = {
        "log_assets": [math.log10(c["assets"]) for c in clients],
        "engagement": [c["engagement"] for c in clients],
        "tenure_years": [float(c["tenure_years"]) for c in clients],
        "digital_share": [c["digital_share"] for c in clients],
    }
    return {
        "clients": len(clients), "movement_rows": len(movements),
        "segmentation": segmentation_summary(clients),
        "money_movements": money_movements(movements),
        "sql_cross_check": sql_cross_check(clients, movements),
        "welch_t_treated_vs_control": welch_t(treated_net, control_net),
        "diff_in_diff": diff_in_diff(clients, movements),
        "vif": vif(features),
        "top_lookalikes": lookalike_scores(clients)[:5],
        "ai_use_cases_ranked": rank_ai_use_cases(),
    }


if __name__ == "__main__":
    import json
    print(json.dumps(run_wealth_analytics(), indent=2))
