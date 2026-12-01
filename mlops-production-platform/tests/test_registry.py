import pytest

from mlops.registry import ModelRegistry


def _registry(tmp_path):
    return ModelRegistry(str(tmp_path / "registry.json"))


def test_register_and_promote_first_version(tmp_path):
    reg = _registry(tmp_path)
    reg.register("v1", {"auc": 0.85}, {"path": "s3://models/v1"})
    verdict = reg.promote("v1", "auc", floors={"auc": 0.8})
    assert verdict["promoted"] is True
    assert reg.production().version == "v1"


def test_promote_rejects_metric_floor(tmp_path):
    reg = _registry(tmp_path)
    reg.register("v1", {"auc": 0.70}, {"path": "s3://models/v1"})
    verdict = reg.promote("v1", "auc", floors={"auc": 0.8})
    assert verdict["promoted"] is False
    assert "floor" in verdict["reason"]
    assert reg.production() is None


def test_promote_rejects_regression(tmp_path):
    reg = _registry(tmp_path)
    reg.register("v1", {"auc": 0.90}, {"path": "s3://models/v1"})
    reg.promote("v1", "auc")
    reg.register("v2", {"auc": 0.88}, {"path": "s3://models/v2"})
    verdict = reg.promote("v2", "auc", min_improvement=0.01)
    assert verdict["promoted"] is False
    assert reg.production().version == "v1"


def test_promote_archives_previous(tmp_path):
    reg = _registry(tmp_path)
    reg.register("v1", {"auc": 0.85}, {"path": "s3://models/v1"})
    reg.promote("v1", "auc")
    reg.register("v2", {"auc": 0.90}, {"path": "s3://models/v2"})
    assert reg.promote("v2", "auc")["promoted"] is True
    assert reg.production().version == "v2"
    assert reg.versions["v1"].stage == "archived"


def test_promote_refuses_cross_dataset(tmp_path):
    reg = _registry(tmp_path)
    reg.register("v1", {"auc": 0.85}, {"path": "s3://models/v1"},
                 dataset_fingerprint="aaa")
    reg.promote("v1", "auc")
    reg.register("v2", {"auc": 0.95}, {"path": "s3://models/v2"},
                 dataset_fingerprint="bbb")
    verdict = reg.promote("v2", "auc")
    assert verdict["promoted"] is False
    assert "different dataset" in verdict["reason"]


def test_rollback_restores_previous(tmp_path):
    reg = _registry(tmp_path)
    reg.register("v1", {"auc": 0.85}, {"path": "s3://models/v1"})
    reg.promote("v1", "auc")
    reg.register("v2", {"auc": 0.90}, {"path": "s3://models/v2"})
    reg.promote("v2", "auc")
    restored = reg.rollback()
    assert restored.version == "v1"
    assert reg.production().version == "v1"


def test_duplicate_version_rejected(tmp_path):
    reg = _registry(tmp_path)
    reg.register("v1", {"auc": 0.85}, {})
    with pytest.raises(ValueError):
        reg.register("v1", {"auc": 0.86}, {})
