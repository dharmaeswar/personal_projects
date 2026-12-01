import pytest

from docstore.hashing import HashRing


def test_replicas_are_deterministic():
    ring = HashRing(["n1", "n2", "n3", "n4", "n5"])
    assert ring.replicas_for("doc-1", 3) == ring.replicas_for("doc-1", 3)


def test_replicas_are_distinct_and_counted():
    ring = HashRing(["n1", "n2", "n3", "n4", "n5"])
    for key in [f"k-{i}" for i in range(50)]:
        replicas = ring.replicas_for(key, 3)
        assert len(replicas) == 3
        assert len(set(replicas)) == 3
        assert ring.owner_for(key) == replicas[0]


def test_count_above_node_count_raises():
    ring = HashRing(["n1", "n2"])
    with pytest.raises(ValueError):
        ring.replicas_for("k", 3)


def test_adding_node_moves_only_some_keys():
    ring = HashRing(["n1", "n2", "n3", "n4", "n5"])
    keys = [f"doc-{i}" for i in range(200)]
    before = {k: ring.owner_for(k) for k in keys}
    ring.add_node("n6")
    changed = sum(1 for k in keys if ring.owner_for(k) != before[k])
    assert 0 < changed < 100  # consistent hashing moves a minority
    assert "n6" in ring.nodes()


def test_removed_node_never_owns_keys():
    ring = HashRing(["n1", "n2", "n3", "n4", "n5"])
    ring.remove_node("n3")
    for i in range(100):
        assert "n3" not in ring.replicas_for(f"k-{i}", 3)


def test_keys_spread_across_nodes():
    ring = HashRing(["n1", "n2", "n3", "n4", "n5"])
    owners = {ring.owner_for(f"k-{i}") for i in range(200)}
    assert len(owners) == 5  # every node owns some keys
