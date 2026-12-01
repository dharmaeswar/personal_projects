import numpy as np
import pytest

from synthdata.render import render
from synthdata.scene import SceneConfig, SceneSampler
from synthdata.validate import (
    FrameValidationError,
    check_drift,
    check_frame,
    dataset_report,
    gate_dataset,
    validate_frame,
)


def _frames(n=20, seed=42):
    cfg = SceneConfig()
    return cfg, [render(SceneSampler(cfg, seed).sample(i)) for i in range(n)]


def test_valid_frames_pass():
    cfg, frames = _frames()
    for frame in frames:
        assert validate_frame(frame, cfg.width, cfg.height) == []
        check_frame(frame, cfg.width, cfg.height)  # no raise


def test_bad_depth_shape_flagged():
    cfg, frames = _frames(1)
    frame = dict(frames[0])
    frame["depth"] = np.zeros((10, 10))
    problems = validate_frame(frame, cfg.width, cfg.height)
    assert any("depth shape" in p for p in problems)
    with pytest.raises(FrameValidationError):
        check_frame(frame, cfg.width, cfg.height)


def test_negative_and_nan_depth_flagged():
    cfg, frames = _frames(1)
    bad = dict(frames[0])
    bad["depth"] = frames[0]["depth"].copy()
    bad["depth"][0, 0] = -1.0
    assert any("negative" in p for p in validate_frame(bad, cfg.width, cfg.height))
    bad["depth"][0, 0] = float("nan")
    assert any("non-finite" in p for p in validate_frame(bad, cfg.width, cfg.height))


def test_unknown_class_id_flagged():
    cfg, frames = _frames(1)
    bad = dict(frames[0])
    bad["mask"] = frames[0]["mask"].copy()
    bad["mask"][0, 0] = 99
    assert any("unknown class ids" in p for p in validate_frame(bad, cfg.width, cfg.height))


def test_bbox_outside_frame_flagged():
    cfg, frames = _frames(1)
    bad = dict(frames[0])
    bad["bboxes"] = [[0, 0, cfg.width + 5, 10, 1]]
    assert any("outside frame" in p for p in validate_frame(bad, cfg.width, cfg.height))


def test_report_sums_and_coverage():
    _, frames = _frames(20)
    report = dataset_report(frames)
    assert report["n_frames"] == 20
    assert abs(sum(report["class_pixel_share"].values()) - 1.0) < 1e-3
    assert all(0.0 <= v <= 1.0 for v in report["class_frame_coverage"].values())
    assert report["depth_m"]["min"] >= 2.0
    assert report["depth_m"]["max"] <= 60.0
    assert sum(report["weather_counts"].values()) == 20


def test_drift_detects_shift_and_passes_match():
    _, frames = _frames(20)
    report = dataset_report(frames)
    assert check_drift(report, dict(report["class_pixel_share"])) == []
    shifted = dict(report["class_pixel_share"])
    shifted["vehicle"] = 0.99
    assert any("vehicle" in p for p in check_drift(report, shifted, tolerance=0.05))


def test_gate_flags_invalid_frames_only():
    cfg, frames = _frames(5)
    bad = dict(frames[2])
    bad["mask"] = frames[2]["mask"].copy()
    bad["mask"][0, 0] = 77
    frames[2] = bad
    gate = gate_dataset(frames, cfg.width, cfg.height)
    assert [i for i, _ in gate["invalid_frames"]] == [2]
    assert gate["report"]["n_frames"] == 5
