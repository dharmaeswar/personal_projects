from etf_analytics.holdings_pipeline import run_pipeline, validate, dedupe, fund_quality, top_holdings

ROWS = [
    {"fund": "AAA", "ticker": "aapl", "shares": 100, "weight_pct": 60.0, "as_of": "2026-12-11"},
    {"fund": "AAA", "ticker": "MSFT", "shares": 50, "weight_pct": 40.0, "as_of": "2026-12-11"},
    {"fund": "AAA", "ticker": "AAPL", "shares": 110, "weight_pct": 61.0, "as_of": "2026-12-11"},
    {"fund": "BBB", "ticker": "XYZ", "shares": -1, "weight_pct": 10.0, "as_of": "2026-12-11"},
    {"fund": "BBB", "ticker": "", "shares": 1, "weight_pct": 10.0, "as_of": "2026-12-11"},
    {"bad": True},
]

def test_validate_rejects_bad_rows():
    clean, errors = validate(ROWS)
    assert len(clean) == 3 and len(errors) == 3

def test_dedupe_keeps_last():
    clean, _ = validate(ROWS)
    d = dedupe(clean)
    assert len(d) == 2 and d[0].ticker == "AAPL" and d[0].shares == 110

def test_fund_quality_complete_flag():
    out = run_pipeline(ROWS)
    assert out["rows_in"] == 6 and out["rows_out"] == 2 and out["rejected"] == 3
    assert out["quality"]["AAA"]["weight_sum"] == 101.0
    assert out["quality"]["AAA"]["complete"] is True

def test_top_holdings_order():
    clean, _ = validate(ROWS)
    assert [h.ticker for h in top_holdings(clean, "AAA")] == ["AAPL", "MSFT"]

def test_weight_over_100_rejected():
    clean, errors = validate([{"fund": "A", "ticker": "T", "shares": 1,
                               "weight_pct": 101, "as_of": "2026-12-11"}])
    assert clean == [] and errors
