import json
import os

import numpy as np

from synthdata.export import export_dataset, load_frames, load_manifest, verify_export
from synthdata.pipeline import run_pipeline
from synthdata.render import render
from synthdata.scene import SceneConfig, SceneSampler


def _frames(n=10, seed=42):
    cfg = SceneConfig()
    return cfg, [render(SceneSampler(cfg, seed).sample(i)) for i in range(n)]


def test_export_writes_manifest_and_frames(tmp_path):
    cfg, frames = _frames()
    out = str(tmp_path / "ds")
    manifest = export_dataset(frames, out, seed=42, config=cfg)
    assert manifest["n_frames"] == 10
    assert manifest["seed"] == 42
    assert manifest["dataset_version"] == "synth-sim-v1"
    assert os.path.exists(os.path.join(out, "frames.jsonl"))
    assert os.path.exists(os.path.join(out, "manifest.json"))
    assert load_manifest(out) == manifest
    assert verify_export(out) == []


def test_export_round_trip_matches(tmp_path):
    cfg, frames = _frames()
    out = str(tmp_path / "ds")
    export_dataset(frames, out, seed=42, config=cfg)
    back = load_frames(out)
    assert len(back) == len(frames)
    for orig, loaded in zip(frames, back):
        assert np.array_equal(loaded["depth"], orig["depth"])
        assert np.array_equal(loaded["mask"], orig["mask"])
        assert loaded["bboxes"] == orig["bboxes"]


def test_verify_catches_tampered_file(tmp_path):
    cfg, frames = _frames()
    out = str(tmp_path / "ds")
    export_dataset(frames, out, seed=42, config=cfg)
    with open(os.path.join(out, "frames.jsonl"), "a", encoding="utf-8") as fh:
        fh.write("{}\n")
    problems = verify_export(out)
    assert any("checksum mismatch" in p for p in problems)


def test_pipeline_deterministic(tmp_path):
    out1, out2 = str(tmp_path / "a"), str(tmp_path / "b")
    r1 = run_pipeline(n_frames=10, seed=5, out_dir=out1)
    r2 = run_pipeline(n_frames=10, seed=5, out_dir=out2)
    assert r1["gate"] == r2["gate"]
    assert r1["manifest"]["files"] == r2["manifest"]["files"]
    assert r1["gate"]["invalid_frames"] == []
    assert r1["gate"]["report"]["n_frames"] == 10


def test_pipeline_rejects_bad_frame_count():
    import pytest

    with pytest.raises(ValueError):
        run_pipeline(n_frames=0)


def test_pipeline_without_export(tmp_path):
    result = run_pipeline(n_frames=5, seed=1)
    assert result["manifest"] is None
    assert result["out_dir"] is None
    assert len(result["frames"]) == 5
