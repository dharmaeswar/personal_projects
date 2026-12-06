"""Tests for model export and optimization for production serving."""

import pytest

from inference_optimizer.export import (
    EMBEDDING_PRESETS,
    RECOMMENDATION_PRESETS,
    EmbeddingModel,
    RecommendationModel,
    optimize_for_serving,
    plan_export,
)


def test_recommendation_embedding_table_bytes():
    rec = RecommendationModel("t", num_users=1000, num_items=2000,
                              embedding_dim=64)
    assert rec.embedding_table_bytes == 3000 * 64 * 4


def test_recommendation_fp16_smaller_than_fp32():
    rec = RECOMMENDATION_PRESETS["rec-small"]
    assert rec.weight_gb(dtype_bytes=2) < rec.weight_gb(dtype_bytes=4)
    assert rec.weight_gb(dtype_bytes=2) > 0


def test_recommendation_score_flops_positive():
    rec = RECOMMENDATION_PRESETS["rec-large"]
    assert rec.score_flops_per_candidate() > 0


def test_recommendation_rejects_bad_sizes():
    with pytest.raises(ValueError):
        RecommendationModel("t", num_users=0, num_items=10, embedding_dim=64)
    with pytest.raises(ValueError):
        RecommendationModel("t", num_users=10, num_items=10,
                            embedding_dim=64, tower_layers=0)


def test_embedding_model_weights_and_bytes():
    emb = EMBEDDING_PRESETS["embed-small"]
    assert emb.weight_gb(dtype_bytes=1) < emb.weight_gb(dtype_bytes=2)
    assert emb.embedding_bytes() == emb.embedding_dim * 4


def test_embedding_flops_grow_with_seq_len():
    emb = EMBEDDING_PRESETS["embed-base"]
    assert emb.flops_per_item(256) == 2 * emb.flops_per_item(128)
    with pytest.raises(ValueError):
        emb.flops_per_item(0)


def test_embedding_rejects_bad_pooling():
    with pytest.raises(ValueError):
        EmbeddingModel("t", layers=2, hidden=64, vocab=1000,
                       embedding_dim=64, pooling="max")


def test_export_plan_passes_for_supported_config():
    plan = plan_export("rec-small", "recommendation", 0.5, "int8", "onnx",
                       hardware_memory_gb=80, max_artifact_gb=8.0)
    assert plan.passes
    assert plan.artifact_size_gb == pytest.approx(0.125)
    assert len(plan.checksum) == 16


def test_export_plan_fails_unsupported_dtype():
    plan = plan_export("rec-small", "recommendation", 0.5, "fp8", "onnx",
                       hardware_memory_gb=80, max_artifact_gb=8.0)
    assert not plan.passes
    assert "dtype supported" in plan.failed_checks


def test_export_plan_fails_oversized_artifact():
    plan = plan_export("glm-4b", "llm", 60.0, "fp32", "tensorrt",
                       hardware_memory_gb=80, max_artifact_gb=8.0)
    assert not plan.passes
    assert "under artifact size budget" in plan.failed_checks


def test_export_plan_rejects_bad_kind():
    with pytest.raises(ValueError):
        plan_export("x", "training", 1.0, "fp16", "onnx",
                    hardware_memory_gb=80, max_artifact_gb=8.0)


def test_export_checksum_is_deterministic():
    kwargs = dict(model_name="m", kind="llm", weight_gb_fp32=2.0,
                  dtype="fp16", runtime="onnx", hardware_memory_gb=80,
                  max_artifact_gb=8.0)
    assert plan_export(**kwargs).checksum == plan_export(**kwargs).checksum


def test_optimize_int8_quarters_size():
    opt = optimize_for_serving(8.0, "int8")
    assert opt["exported_gb"] == pytest.approx(2.0)
    assert opt["memory_traffic_factor"] == pytest.approx(4.0)


def test_optimize_rejects_unsupported_dtype():
    with pytest.raises(ValueError):
        optimize_for_serving(8.0, "fp8")
