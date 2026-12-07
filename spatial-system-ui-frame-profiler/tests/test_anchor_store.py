"""Tests for the spatial anchor store."""

import json
import os
import tempfile

import pytest

from spatial_ui.anchor_store import Anchor, AnchorStore
from spatial_ui.geometry import Vec3

ORIGIN = Vec3(0.0, 0.0, 0.0)


def _store():
    store = AnchorStore()
    store.insert(Anchor("sofa", Vec3(0.0, 0.0, -2.0), (1.0, 0.0, 0.0),
                        tags=("furniture", "living-room"), surface="device"))
    store.insert(Anchor("table", Vec3(1.0, 0.0, -2.0), (0.9, 0.1, 0.0),
                        tags=("furniture",), surface="cloud"))
    store.insert(Anchor("lamp", Vec3(-1.0, 0.5, -1.0), (0.0, 1.0, 0.0),
                        tags=("light",), surface="device"))
    return store


def test_insert_and_get():
    store = _store()
    assert len(store) == 3
    assert store.get("sofa").position == Vec3(0.0, 0.0, -2.0)
    with pytest.raises(KeyError):
        store.get("missing")


def test_duplicate_insert_rejected():
    store = _store()
    with pytest.raises(ValueError):
        store.insert(Anchor("sofa", Vec3(0.0, 0.0, -3.0), (0.0, 0.0, 1.0)))


def test_mixed_embedding_dims_rejected():
    store = _store()
    with pytest.raises(ValueError):
        store.insert(Anchor("rug", Vec3(0.0, 0.0, -1.0), (1.0, 0.0)))


def test_delete_and_reinsert():
    store = _store()
    store.delete("lamp")
    assert len(store) == 2
    store.insert(Anchor("lamp", Vec3(-1.0, 0.5, -1.0), (0.0, 1.0, 0.0)))
    assert len(store) == 3
    with pytest.raises(KeyError):
        store.delete("lamp2")


def test_query_by_tag():
    store = _store()
    found = store.query(tags=("furniture",))
    assert {a.anchor_id for a in found} == {"sofa", "table"}
    assert store.query(tags=("furniture", "living-room"))[0].anchor_id == "sofa"
    assert store.query(tags=("nope",)) == []


def test_query_by_surface():
    store = _store()
    assert {a.anchor_id for a in store.query(surface="cloud")} == {"table"}
    assert len(store.query(surface="device")) == 2


def test_query_within_distance():
    store = _store()
    found = store.query(within_m=2.1, origin=ORIGIN)
    assert {a.anchor_id for a in found} == {"sofa", "lamp"}
    with pytest.raises(ValueError):
        store.query(within_m=2.0)  # origin missing


def test_nearest_by_embedding():
    store = _store()
    top = store.nearest((1.0, 0.0, 0.0), k=2)
    assert top[0][0] == "sofa"
    assert top[0][1] == pytest.approx(1.0)
    assert top[1][0] == "table"
    assert top[1][1] > 0.9
    assert len(store.nearest((1.0, 0.0, 0.0), k=10)) == 3


def test_nearest_empty_store():
    assert AnchorStore().nearest((1.0, 0.0, 0.0)) == []


def test_nearest_wrong_dim_rejected():
    store = _store()
    with pytest.raises(ValueError):
        store.nearest((1.0, 0.0))


def test_save_and_load_round_trip():
    store = _store()
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "anchors.json")
        store.save(path)
        loaded = AnchorStore.load(path)
    assert len(loaded) == 3
    assert loaded.get("table").surface == "cloud"
    assert loaded.get("table").tags == ("furniture",)
    assert loaded.nearest((1.0, 0.0, 0.0), k=1)[0][0] == "sofa"


def test_empty_embedding_rejected():
    with pytest.raises(ValueError):
        Anchor("bad", Vec3(0.0, 0.0, 0.0), ())
