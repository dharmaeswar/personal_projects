"""Tests for the conversation dataset and the dev/test split."""

from assistant_eval.dataset import build_conversations, split_dev_test


def test_build_is_deterministic():
    a = build_conversations(48, seed=7)
    b = build_conversations(48, seed=7)
    assert a == b


def test_conversation_shape():
    convs = build_conversations(48)
    assert len(convs) == 48
    for c in convs:
        assert c["id"] and c["intent"] in {
            "vehicle_report", "charging", "warranty", "connectivity",
            "navigation", "climate", "service_scheduling", "account"}
        assert len(c["turns"]) >= 2
        assert c["ground_truth"]
        assert 0.0 <= c["human"]["accuracy"] <= 1.0
        assert isinstance(c["human"]["task_success"], bool)


def test_good_responses_match_ground_truth():
    convs = build_conversations(48)
    good = [c for c in convs if c["fault"] == "good"]
    assert good, "seeded data should contain good responses"
    for c in good:
        for v in c["ground_truth"].values():
            if isinstance(v, (int, float)):
                assert str(v) in c["assistant_response"]


def test_faults_present():
    convs = build_conversations(48)
    faults = {c["fault"] for c in convs}
    assert "hallucinated_figure" in faults
    assert "good" in faults
    faulty = [c for c in convs if c["fault"] != "good"]
    assert all(c["human"]["task_success"] is False for c in faulty)


def test_split_has_no_leakage():
    convs = build_conversations(48)
    dev, test = split_dev_test(convs)
    assert len(dev) == 36 and len(test) == 12
    dev_ids = {c["id"] for c in dev}
    test_ids = {c["id"] for c in test}
    assert not dev_ids & test_ids
    assert dev_ids | test_ids == {c["id"] for c in convs}
