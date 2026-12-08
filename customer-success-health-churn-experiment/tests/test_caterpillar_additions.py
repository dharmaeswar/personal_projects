"""Tests for the Caterpillar addition: feedback text analysis (NLP)."""
from customer_success import data, text_feedback as tf


def test_tokenize_lowercases_and_strips_punctuation():
    assert tf.tokenize("Support Was GREAT! Really helpful.") == [
        "support", "was", "great", "really", "helpful",
    ]
    assert tf.tokenize("") == []
    assert tf.tokenize(None) == []


def test_tag_themes_single_and_multiple():
    assert tf.tag_themes("the app crashes every morning") == ["reliability"]
    assert tf.tag_themes("support was slow and pricing is expensive") == [
        "pricing", "reliability", "support",
    ]


def test_tag_themes_phrase_wins_over_single_word():
    # "first invoice" is onboarding, not pricing.
    assert tf.tag_themes("the first invoice step failed") == ["onboarding"]
    assert tf.tag_themes("no comment at all") == []


def test_sentiment_sign_and_range():
    assert tf.sentiment("love it, great and excellent") == 1.0
    assert tf.sentiment("hate it, terrible and broken") == -1.0
    assert tf.sentiment("the invoice arrived on tuesday") == 0.0
    assert -1.0 <= tf.sentiment("great but frustrating and slow") <= 1.0


def test_analyze_feedback_shape():
    out = tf.analyze_feedback("support was great, fast response")
    assert out["themes"] == ["support"]
    assert out["sentiment"] == 1.0
    assert out["tokens"] == 5


def test_generate_feedback_deterministic():
    customers = data.generate(n=200)
    first = tf.generate_feedback(customers)
    second = tf.generate_feedback(customers)
    assert first == second
    assert first, "expected some comments for 200 customers"
    assert all(set(f) >= {"customer_id", "text", "themes", "sentiment"}
               for f in first)


def test_generate_feedback_unhappy_customers_comment_more():
    customers = data.generate(n=2400)
    feedback = tf.generate_feedback(customers)
    counts = {}
    for f in feedback:
        counts[f["customer_id"]] = counts.get(f["customer_id"], 0) + 1
    low = [c for c in customers if c["latent"] < 0.3]
    high = [c for c in customers if c["latent"] > 0.7]
    low_rate = sum(counts.get(c["customer_id"], 0) for c in low) / len(low)
    high_rate = sum(counts.get(c["customer_id"], 0) for c in high) / len(high)
    assert low_rate > high_rate


def test_theme_churn_table_negative_themes_churn_more():
    customers = data.generate(n=2400)
    feedback = tf.generate_feedback(customers)
    rows = {r["theme"]: r for r in tf.theme_churn_table(customers, feedback)}
    assert set(rows) == set(tf.THEMES)
    for theme in ("support", "reliability"):
        r = rows[theme]
        assert r["churn_rate_mentioning"] > r["churn_rate_not_mentioning"]


def test_sentiment_by_band_ordered():
    customers = data.generate(n=2400)
    feedback = tf.generate_feedback(customers)
    by_band = tf.sentiment_by_band(customers, feedback)
    assert set(by_band) == {"Healthy", "Watch", "At-Risk"}
    assert by_band["Healthy"] > by_band["Watch"] > by_band["At-Risk"]


def test_text_features_flags_and_sentiment():
    feedback = [
        tf.analyze_feedback("support was terrible, waiting forever"),
        tf.analyze_feedback("love the dashboard, great features"),
    ]
    feedback[0]["customer_id"] = 1
    feedback[1]["customer_id"] = 1
    feats = tf.text_features_for(1, feedback)
    assert feats["theme_support"] == 1
    assert feats["theme_features"] == 1
    assert feats["theme_pricing"] == 0
    assert feats["mean_sentiment"] == 0.0  # -1 and +1 average out
    assert tf.text_features_for(99, feedback)["mean_sentiment"] == 0.0
