import pytest

from identity_service.graph import IdentityGraph, UnionFind, make_identifier


def test_make_identifier_formats_type_and_value():
    assert make_identifier("device_id", " tv-1 ") == "device_id:tv-1"


def test_make_identifier_rejects_unknown_type():
    with pytest.raises(ValueError):
        make_identifier("ssn", "123")


def test_make_identifier_rejects_empty_value():
    with pytest.raises(ValueError):
        make_identifier("device_id", "  ")


def test_union_find_merges_and_finds_root():
    uf = UnionFind()
    uf.union("a", "b")
    uf.union("b", "c")
    assert uf.find("a") == uf.find("c")
    assert len(uf) == 3


def test_link_single_identifier_forms_singleton_cluster():
    graph = IdentityGraph()
    cluster = graph.link(["device_id:tv-1"])
    assert cluster == "device_id:tv-1"
    assert graph.members("device_id:tv-1") == ["device_id:tv-1"]


def test_link_merges_transitively_across_calls():
    graph = IdentityGraph()
    graph.link(["device_id:tv-1", "email_hash:e-1"])
    graph.link(["maid:m-1", "email_hash:e-1"])
    members = graph.members("maid:m-1")
    assert members == ["device_id:tv-1", "email_hash:e-1", "maid:m-1"]


def test_cluster_id_is_smallest_member_regardless_of_link_order():
    g1 = IdentityGraph()
    g1.link(["maid:m-1", "cookie_id:c-1"])
    g2 = IdentityGraph()
    g2.link(["cookie_id:c-1", "maid:m-1"])
    assert g1.cluster_id("maid:m-1") == g2.cluster_id("maid:m-1") == "cookie_id:c-1"


def test_link_is_idempotent():
    graph = IdentityGraph()
    graph.link(["device_id:tv-1", "cookie_id:c-1"])
    before = graph.clusters()
    graph.link(["cookie_id:c-1", "device_id:tv-1"])
    assert graph.clusters() == before


def test_link_requires_at_least_one_identifier():
    with pytest.raises(ValueError):
        IdentityGraph().link([])


def test_separate_clusters_stay_separate():
    graph = IdentityGraph()
    graph.link(["device_id:tv-1", "cookie_id:c-1"])
    graph.link(["device_id:tv-2"])
    assert len(graph) == 2
    assert graph.cluster_id("device_id:tv-2") == "device_id:tv-2"
