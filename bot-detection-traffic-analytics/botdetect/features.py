"""Feature extraction from per-account traffic / account / behavioural data.

One input record is a dict describing one account's recent activity on
a developer platform (requests, sessions, repo interactions, API
usage). The output is a fixed numeric feature vector plus the raw
identity signals (IP subnet, user-agent string, creation day) used by
the coordinated-activity clustering step.
"""

import math

FEATURES = [
    "log_requests_per_day",
    "error_rate",
    "endpoint_diversity",
    "ua_count",
    "ip_count",
    "log_account_age_days",
    "log_downloads_per_day",
    "log_likes_per_day",
    "night_share",
    "api_share",
    "requests_per_session",
]


def _log1p(x):
    return math.log1p(max(0.0, float(x)))


def extract_features(record):
    """Turn one account activity record into a feature dict.

    Missing fields default to neutral values so a partial record still
    scores instead of crashing the pipeline.
    """
    requests = float(record.get("requests_per_day", 0.0))
    sessions = max(1.0, float(record.get("sessions_per_day", 1.0)))
    endpoints = float(record.get("distinct_endpoints", 0.0))
    features = {
        "log_requests_per_day": _log1p(requests),
        "error_rate": float(record.get("error_rate", 0.0)),
        "endpoint_diversity": min(1.0, endpoints / max(1.0, requests)) if requests > 0 else 0.0,
        "ua_count": float(record.get("ua_count", 1.0)),
        "ip_count": float(record.get("ip_count", 1.0)),
        "log_account_age_days": _log1p(record.get("account_age_days", 0.0)),
        "log_downloads_per_day": _log1p(record.get("downloads_per_day", 0.0)),
        "log_likes_per_day": _log1p(record.get("likes_per_day", 0.0)),
        "night_share": float(record.get("night_share", 0.0)),
        "api_share": float(record.get("api_share", 0.0)),
        "requests_per_session": requests / sessions,
    }
    return features


def feature_vector(record):
    """Ordered list of feature values, in FEATURES order."""
    feats = extract_features(record)
    return [feats[name] for name in FEATURES]


def identity_signals(record):
    """Signals used to link accounts into coordinated clusters."""
    return {
        "account_id": record.get("account_id"),
        "ip_subnet": record.get("ip_subnet"),
        "user_agent": record.get("user_agent"),
        "created_day": int(record.get("created_day", 0)),
    }
