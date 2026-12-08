"""Tests for ads_etl.spec_conformance — QA spec checks on served ads."""

from ads_etl.spec_conformance import (
    check_batch,
    check_response,
    render_report,
)


def _valid_video(**overrides):
    response = {
        "ad_id": "ad-001",
        "campaign_id": "camp-01",
        "creative_id": "cr-01",
        "format": "video",
        "duration_sec": 30,
        "tracking_urls": ["https://track.example.com/imp"],
        "daily_budget_usd": 500.00,
        "bid_cpc_usd": 2.50,
        "targeting": {"geo": "US-NY", "device": "ctv"},
        "frequency_cap": 3,
    }
    response.update(overrides)
    return response


def test_valid_video_passes():
    result = check_response(_valid_video())
    assert result.passed
    assert result.violations == []


def test_valid_display_passes_with_zero_duration():
    result = check_response(
        _valid_video(format="display", duration_sec=0, creative_id="cr-02")
    )
    assert result.passed


def test_missing_required_field_fails_spec01():
    response = _valid_video()
    del response["creative_id"]
    result = check_response(response)
    assert not result.passed
    assert "SPEC-01" in result.failed_rules


def test_non_dict_response_fails_spec01():
    result = check_response("not-a-response")  # type: ignore[arg-type]
    assert not result.passed
    assert result.failed_rules == ["SPEC-01"]


def test_blank_ad_id_fails_spec08():
    result = check_response(_valid_video(ad_id="   "))
    assert "SPEC-08" in result.failed_rules


def test_unknown_format_fails_spec02():
    result = check_response(_valid_video(format="audio"))
    assert "SPEC-02" in result.failed_rules


def test_video_too_short_and_too_long_fail_spec03():
    assert "SPEC-03" in check_response(_valid_video(duration_sec=3)).failed_rules
    assert "SPEC-03" in check_response(_valid_video(duration_sec=150)).failed_rules


def test_display_with_duration_fails_spec03():
    result = check_response(_valid_video(format="display", duration_sec=15))
    assert "SPEC-03" in result.failed_rules


def test_non_numeric_duration_fails_spec03():
    result = check_response(_valid_video(duration_sec="30"))
    assert "SPEC-03" in result.failed_rules


def test_bad_tracking_url_fails_spec04():
    result = check_response(
        _valid_video(tracking_urls=["ftp://track.example.com/imp"])
    )
    assert "SPEC-04" in result.failed_rules
    assert "SPEC-04" in check_response(_valid_video(tracking_urls=[])).failed_rules


def test_zero_budget_and_over_cap_bid_fail_spec05():
    assert "SPEC-05" in check_response(
        _valid_video(daily_budget_usd=0)
    ).failed_rules
    assert "SPEC-05" in check_response(_valid_video(bid_cpc_usd=75.00)).failed_rules


def test_empty_targeting_fails_spec06():
    result = check_response(_valid_video(targeting={}))
    assert "SPEC-06" in result.failed_rules
    result = check_response(_valid_video(targeting={"language": "en"}))
    assert "SPEC-06" in result.failed_rules


def test_zero_frequency_cap_fails_spec07():
    result = check_response(_valid_video(frequency_cap=0))
    assert "SPEC-07" in result.failed_rules


def test_optional_fields_may_be_absent():
    response = _valid_video()
    for key in ("daily_budget_usd", "bid_cpc_usd", "targeting", "frequency_cap"):
        del response[key]
    assert check_response(response).passed


def test_batch_summary_counts_and_groups_by_rule():
    batch = [
        _valid_video(),
        _valid_video(ad_id="ad-002", format="audio"),
        _valid_video(ad_id="ad-003", duration_sec=200),
    ]
    summary = check_batch(batch)
    assert summary["total"] == 3
    assert summary["passed"] == 1
    assert summary["failed"] == 2
    assert summary["violations_by_rule"] == {"SPEC-02": 1, "SPEC-03": 1}


def test_render_report_names_failed_rules():
    summary = check_batch([_valid_video(), _valid_video(ad_id="ad-002", format="audio")])
    text = render_report(summary)
    assert "Responses checked: 2" in text
    assert "Passed: 1   Failed: 1" in text
    assert "SPEC-02" in text
    assert "[PASS] ad-001" in text
    assert "[FAIL] ad-002" in text
