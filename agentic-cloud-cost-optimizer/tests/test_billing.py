from cost_optimizer.billing import daily_totals, ingest, total_cost, validate_row


def good_row(**over):
    row = {"service": "audience-api", "date": "2026-11-10", "resource_id": "api-1",
           "team": "seam", "cost_usd": 120.0,
           "tags": {"team": "seam", "cost-center": "cc-4100", "environment": "prod"}}
    row.update(over)
    return row


def test_valid_row_has_no_errors():
    assert validate_row(good_row()) == []


def test_missing_field_and_bad_cost_quarantined_with_reasons():
    errors = validate_row(good_row(service="", cost_usd=-3))
    assert "missing service" in errors
    assert "cost_usd must be a non-negative number" in errors


def test_bad_date_format_flagged():
    assert "date must be YYYY-MM-DD" in validate_row(good_row(date="11/10/2026"))


def test_ingest_splits_and_flags_high_quarantine_rate():
    rows = [good_row(), good_row(cost_usd="free"), good_row(date="bad")]
    report = ingest(rows)
    assert report["accepted_count"] == 1
    assert report["quarantined_count"] == 2
    assert report["flagged"] is True
    assert report["quarantined"][0]["reasons"]


def test_ingest_empty_input_is_not_flagged():
    report = ingest([])
    assert report["accepted_count"] == 0 and report["flagged"] is False


def test_daily_totals_sorted_and_filtered_by_service():
    rows = [good_row(date="2026-11-02", cost_usd=10.0),
            good_row(date="2026-11-01", cost_usd=5.0, service="other"),
            good_row(date="2026-11-01", cost_usd=7.0)]
    assert daily_totals(rows) == [("2026-11-01", 12.0), ("2026-11-02", 10.0)]
    assert daily_totals(rows, service="other") == [("2026-11-01", 5.0)]


def test_total_cost_rounds_to_cents():
    assert total_cost([good_row(cost_usd=10.005), good_row(cost_usd=0.005)]) == 10.01
