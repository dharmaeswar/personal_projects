"""Tests for coordinated-activity clustering."""

from botdetect.clustering import find_clusters, flag_clusters


def _sig(account_id, ip, ua, day):
    return {"account_id": account_id, "ip_subnet": ip, "user_agent": ua, "created_day": day}


def test_shared_subnet_ua_and_close_creation_links():
    signals = [
        _sig("a", "10.0.0.1", "ua-1", 3),
        _sig("b", "10.0.0.1", "ua-1", 5),
        _sig("c", "10.0.0.9", "ua-9", 100),
    ]
    clusters = find_clusters(signals)
    assert ["a", "b"] in clusters
    assert all("c" not in cluster for cluster in clusters)


def test_subnet_alone_does_not_link():
    # Same subnet, different user-agents: could be NAT, not coordination.
    signals = [
        _sig("a", "10.0.0.1", "ua-1", 1),
        _sig("b", "10.0.0.1", "ua-2", 2),
    ]
    assert find_clusters(signals) == []


def test_user_agent_alone_does_not_link():
    # Same user-agent, different subnets: one popular client, not a wave.
    signals = [
        _sig("a", "10.0.0.1", "bot-ua", 1),
        _sig("b", "10.0.0.2", "bot-ua", 2),
    ]
    assert find_clusters(signals) == []


def test_creation_window_blocks_stale_link():
    signals = [
        _sig("a", "10.0.0.1", "ua-1", 0),
        _sig("b", "10.0.0.1", "ua-1", 90),
    ]
    assert find_clusters(signals) == []


def test_transitive_links_form_one_cluster():
    signals = [
        _sig("a", "10.0.0.1", "ua-1", 1),
        _sig("b", "10.0.0.1", "ua-1", 2),
        _sig("c", "10.0.0.1", "ua-1", 3),
    ]
    assert find_clusters(signals) == [["a", "b", "c"]]


def test_singletons_are_not_clusters():
    signals = [_sig("a", "10.0.0.1", "ua-1", 1)]
    assert find_clusters(signals) == []


def test_flag_clusters_requires_size_and_score():
    clusters = [["a", "b", "c"], ["d", "e", "f", "g"]]
    scores = {"a": 5.0, "b": 5.0, "c": 5.0, "d": 0.5, "e": 0.5, "f": 0.5, "g": 0.5}
    flagged = flag_clusters(clusters, scores)
    assert len(flagged) == 1
    assert flagged[0]["members"] == ["a", "b", "c"]
    assert flagged[0]["size"] == 3


def test_flag_clusters_sorted_most_suspicious_first():
    clusters = [["a", "b", "c"], ["d", "e", "f"]]
    scores = {"a": 3.0, "b": 3.0, "c": 3.0, "d": 9.0, "e": 9.0, "f": 9.0}
    flagged = flag_clusters(clusters, scores)
    assert flagged[0]["members"] == ["d", "e", "f"]
