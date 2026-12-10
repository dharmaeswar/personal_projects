import pytest

from botdetect.alert_triage import Alert, triage_alerts


def alert(alert_id, account="acct-1", signature="impossible_travel",
          score=0.9, hour=0.0, contributors=("geo_velocity",)):
    return Alert(alert_id, account, signature, score, hour, contributors)


def test_low_score_alerts_are_suppressed_as_noise():
    result = triage_alerts([alert("a1", score=0.9), alert("a2", account="acct-2", score=0.2)])
    assert result["queued"] == 1
    assert result["suppressed_low_value"] == 1
    assert result["queue"][0]["alert_id"] == "a1"


def test_threshold_boundary_is_kept():
    result = triage_alerts([alert("a1", score=0.5)], threshold=0.5)
    assert result["queued"] == 1


def test_repeats_inside_window_dedupe_to_highest_score():
    result = triage_alerts([
        alert("a1", score=0.7, hour=0.0),
        alert("a2", score=0.95, hour=5.0),
        alert("a3", score=0.8, hour=10.0),
    ])
    assert result["queued"] == 1
    assert result["deduped_repeats"] == 2
    assert result["queue"][0]["alert_id"] == "a2"


def test_repeats_outside_window_are_kept():
    result = triage_alerts([alert("a1", hour=0.0), alert("a2", hour=48.0)])
    assert result["queued"] == 2
    assert result["deduped_repeats"] == 0


def test_different_signature_or_account_not_deduped():
    result = triage_alerts([
        alert("a1"),
        alert("a2", signature="failed_login_burst"),
        alert("a3", account="acct-2"),
    ])
    assert result["queued"] == 3
    assert result["queue_by_signature"] == {
        "failed_login_burst": 1, "impossible_travel": 2}


def test_queue_ranked_by_score_with_explanations():
    result = triage_alerts([
        alert("a1", account="acct-1", score=0.6, contributors=("burst_rate",)),
        alert("a2", account="acct-2", score=0.99, contributors=("geo_velocity", "new_asn")),
    ])
    assert [q["alert_id"] for q in result["queue"]] == ["a2", "a1"]
    assert "geo_velocity, new_asn" in result["queue"][0]["explanation"]


def test_noise_reduction_rate_and_empty_input():
    result = triage_alerts([alert("a1"), alert("a2", account="x", score=0.1),
                            alert("a3", account="y", score=0.1), alert("a4", account="z", score=0.1)])
    assert result["noise_reduction_rate"] == 0.75
    empty = triage_alerts([])
    assert empty["queued"] == 0 and empty["noise_reduction_rate"] == 0.0


def test_invalid_score_rejected():
    with pytest.raises(ValueError):
        alert("a1", score=1.5)
