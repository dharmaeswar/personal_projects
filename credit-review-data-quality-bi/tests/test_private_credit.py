from credit_review_bi.private_credit import (
    MSSQL_QUERIES, build_portfolio, clean_portfolio, dashboard_specs,
    portfolio_metrics, reconcile_sql)


def setup():
    loans = build_portfolio()
    clean, quarantined = clean_portfolio(loans)
    return loans, clean, quarantined, portfolio_metrics(clean)


def test_seeded_portfolio_shape():
    loans, clean, _, metrics = setup()
    assert len(loans) == 123 and len(clean) == 120
    assert metrics["loan_count"] == 120


def test_quarantine_names_every_defect():
    _, _, quarantined, _ = setup()
    reasons = {r for _, r in quarantined}
    assert reasons == {"duplicate loan_id", "negative funded/commitment",
                       "funded exceeds commitment"}


def test_unfunded_is_commitment_minus_funded():
    _, _, _, m = setup()
    assert abs(m["unfunded_musd"] -
               (m["total_commitment_musd"] - m["total_funded_musd"])) < 0.02


def test_sector_and_strategy_breakdowns_sum_to_total():
    _, _, _, m = setup()
    for key in ("funded_by_sector", "funded_by_strategy", "funded_by_rating",
                "maturity_wall"):
        assert abs(sum(m[key].values()) - m["total_funded_musd"]) < 0.05


def test_wa_spread_within_loan_range():
    _, clean, _, m = setup()
    assert min(l["spread_bps"] for l in clean) <= m["wa_spread_bps"] \
        <= max(l["spread_bps"] for l in clean)


def test_concentration_bounds():
    _, _, _, m = setup()
    assert 0 < m["top_borrower_share_pct"] < 100
    assert 0 < m["borrower_hhi"] <= 1


def test_sql_reconciles_with_python():
    _, clean, _, m = setup()
    result = reconcile_sql(clean, m)
    assert result["all_match"] and all(result["checks"].values())


def test_mssql_catalogue_is_tsql_and_quarantine_aware():
    assert set(MSSQL_QUERIES) == {"exposure_by_sector_strategy", "maturity_wall",
                                  "top_borrowers", "stale_nav_check"}
    assert "TOP (10)" in MSSQL_QUERIES["top_borrowers"]
    assert all("is_quarantined = 0" in q for q in MSSQL_QUERIES.values())


def test_dashboard_specs_cover_both_platforms():
    _, _, _, m = setup()
    specs = dashboard_specs(m)
    assert len(specs["power_bi"]["pages"]) == 2
    assert len(specs["tableau"]["worksheets"]) == 3
    assert specs["headline_funded_musd"] == m["total_funded_musd"]
