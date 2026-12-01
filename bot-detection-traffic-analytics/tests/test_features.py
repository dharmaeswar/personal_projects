"""Tests for feature extraction."""

import math

from botdetect.features import FEATURES, extract_features, feature_vector, identity_signals

BASE = {
    "account_id": "acct-0001",
    "requests_per_day": 100,
    "sessions_per_day": 5,
    "distinct_endpoints": 20,
    "error_rate": 0.05,
    "ua_count": 2,
    "ip_count": 1,
    "account_age_days": 100,
    "downloads_per_day": 10,
    "likes_per_day": 3,
    "night_share": 0.2,
    "api_share": 0.5,
    "ip_subnet": "198.51.100.7",
    "user_agent": "browser-a",
    "created_day": 120,
}


def test_feature_vector_length_and_order():
    vec = feature_vector(BASE)
    assert len(vec) == len(FEATURES) == 11
    feats = extract_features(BASE)
    assert vec[0] == feats["log_requests_per_day"]
    assert vec[1] == feats["error_rate"]


def test_log_features_use_log1p():
    feats = extract_features(BASE)
    assert feats["log_requests_per_day"] == math.log1p(100)
    assert feats["log_account_age_days"] == math.log1p(100)


def test_endpoint_diversity_is_capped_at_one():
    rec = dict(BASE, requests_per_day=10, distinct_endpoints=50)
    assert extract_features(rec)["endpoint_diversity"] == 1.0


def test_endpoint_diversity_zero_when_no_requests():
    rec = dict(BASE, requests_per_day=0, distinct_endpoints=0)
    assert extract_features(rec)["endpoint_diversity"] == 0.0


def test_requests_per_session_divides_by_sessions():
    feats = extract_features(BASE)
    assert feats["requests_per_session"] == 20.0


def test_missing_fields_default_safely():
    feats = extract_features({})
    assert feats["log_requests_per_day"] == 0.0
    assert feats["error_rate"] == 0.0
    assert feats["requests_per_session"] == 0.0


def test_identity_signals_passthrough():
    sig = identity_signals(BASE)
    assert sig["account_id"] == "acct-0001"
    assert sig["ip_subnet"] == "198.51.100.7"
    assert sig["user_agent"] == "browser-a"
    assert sig["created_day"] == 120
