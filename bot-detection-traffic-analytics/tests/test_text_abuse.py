"""Tests for the text-message abuse classifier (Zoom addition)."""
import pytest

from botdetect import text_abuse


@pytest.fixture(scope="module")
def messages():
    return text_abuse.generate_messages()


@pytest.fixture(scope="module")
def report(messages):
    return text_abuse.train_and_evaluate(messages)


def test_generate_messages_is_deterministic():
    assert text_abuse.generate_messages() == text_abuse.generate_messages()
    assert len(text_abuse.generate_messages()) == 800


def test_generate_messages_segments(messages):
    assert set(m["segment"] for m in messages) == set(text_abuse.SEGMENTS)
    counts = {s: sum(1 for m in messages if m["segment"] == s) for s in text_abuse.SEGMENTS}
    assert counts["legit"] > counts["spam"] > 0
    assert all(m["text"] for m in messages)


def test_extract_features_counts_links_and_urgency():
    features = dict(zip(text_abuse.FEATURE_NAMES, text_abuse.extract_features(
        "FREE prize winner click here now http://promo.example !!!")))
    assert features["link_count"] == 1.0
    assert features["urgency_token_count"] >= 4.0
    assert features["exclamation_count"] == 3.0
    assert features["insult_token_count"] == 0.0


def test_extract_features_counts_insults():
    features = dict(zip(text_abuse.FEATURE_NAMES, text_abuse.extract_features(
        "You are such an idiot nobody likes you shut up loser")))
    assert features["insult_token_count"] >= 4.0
    assert features["link_count"] == 0.0


def test_extract_features_legit_message_is_quiet():
    features = dict(zip(text_abuse.FEATURE_NAMES, text_abuse.extract_features(
        "Thanks everyone, sharing the slides after the call")))
    assert features["link_count"] == 0.0
    assert features["urgency_token_count"] == 0.0
    assert features["insult_token_count"] == 0.0
    assert features["caps_share"] < 0.1


def test_extract_features_empty_text_is_zero():
    assert text_abuse.extract_features("") == [0.0] * len(text_abuse.FEATURE_NAMES)


def test_features_separate_abuse_from_legit(messages):
    def _mean(segment, name):
        idx = text_abuse.FEATURE_NAMES.index(name)
        vals = [text_abuse.extract_features(m["text"])[idx]
                for m in messages if m["segment"] == segment]
        return sum(vals) / len(vals)

    assert _mean("spam", "urgency_token_count") > _mean("legit", "urgency_token_count")
    assert _mean("harassment", "insult_token_count") > _mean("legit", "insult_token_count")
    assert _mean("phishing", "link_count") > _mean("legit", "link_count")


def test_train_and_evaluate_splits(report):
    assert report["train_size"] == 480
    assert report["test_size"] == 320
    assert 0.0 < report["threshold"] < 1.0


def test_text_classifier_quality(report):
    # Templates are disjoint by construction, so the bar is a pipeline
    # check: the classifier must separate the seeded classes cleanly.
    assert report["f1"] >= 0.95
    assert report["precision"] >= 0.95
    assert report["recall"] >= 0.95
    assert report["false_positive_rate"] <= 0.02
    assert report["roc_auc"] >= 0.95


def test_text_classifier_per_segment_recall(report):
    for segment in text_abuse.ABUSE_SEGMENTS:
        assert report["per_segment"][segment]["recall"] >= 0.9
        assert report["per_segment"][segment]["n"] > 0
