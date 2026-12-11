from client_analytics.peer_benchmarking import (
    METRICS, benchmark_client, driver_decomposition, executive_summary,
    synthetic_peers, validate_peers,
)

CLIENT = {
    "institution": "Client", "segment": "consumer_credit",
    "revenue_per_account": 260.0, "portfolio_profitability_pct": 1.9,
    "growth_pct": 3.0, "engagement_rate": 0.45,
    "credit_loss_pct": 4.9, "operating_expense_ratio": 0.62,
}


def test_synthetic_peers_seeded_and_valid():
    peers = synthetic_peers()
    assert peers == synthetic_peers()
    valid, exceptions = validate_peers(peers)
    assert len(valid) == 24 and exceptions == []


def test_validation_queues_bad_rows():
    bad = [dict(CLIENT), dict(CLIENT),
           {**CLIENT, "institution": "X", "engagement_rate": 1.4},
           {**CLIENT, "institution": "Y", "growth_pct": None}]
    valid, exceptions = validate_peers(bad)
    assert len(valid) == 1 and len(exceptions) == 3


def test_benchmark_rows_cover_all_metrics():
    rows = benchmark_client(CLIENT, synthetic_peers())
    assert [r["metric"] for r in rows] == list(METRICS)
    for r in rows:
        assert 0 <= r["percentile"] <= 100


def test_lower_is_better_gap_sign():
    peers = synthetic_peers()
    worst = {**CLIENT, "credit_loss_pct": 99.0}
    row = [r for r in benchmark_client(worst, peers)
           if r["metric"] == "credit_loss_pct"][0]
    assert row["percentile"] == 0.0 and row["gap_to_median"] > 0


def test_driver_decomposition_sums_to_total():
    peers = synthetic_peers()
    median_row = {m: sorted(p[m] for p in peers)[len(peers) // 2]
                  for m in METRICS}
    d = driver_decomposition(CLIENT, median_row)
    parts = (d["revenue_driver_pp"] + d["credit_driver_pp"]
             + d["opex_driver_pp"] + d["residual_pp"])
    assert abs(parts - d["total_gap_pp"]) < 1e-9


def test_executive_summary_one_line_per_metric():
    lines = executive_summary(benchmark_client(CLIENT, synthetic_peers()))
    assert len(lines) == len(METRICS)
    assert all("percentile" in line for line in lines)
