import pytest


def test_iou_identical_boxes_is_one():
    from labeling.records import Box
    a = Box("vehicle", 10, 10, 100, 50)
    assert a.iou(Box("vehicle", 10, 10, 100, 50)) == 1.0


def test_iou_disjoint_boxes_is_zero():
    from labeling.records import Box
    a = Box("vehicle", 0, 0, 10, 10)
    assert a.iou(Box("vehicle", 100, 100, 10, 10)) == 0.0


def test_iou_partial_overlap_between_zero_and_one():
    from labeling.records import Box
    a = Box("vehicle", 0, 0, 100, 100)
    b = Box("vehicle", 50, 0, 100, 100)
    assert 0.0 < a.iou(b) < 1.0


def test_make_frames_is_seeded_and_reproducible():
    from labeling.records import make_frames
    a = make_frames(10, seed=3)
    b = make_frames(10, seed=3)
    assert [f.frame_id for f in a] == [f.frame_id for f in b]
    assert [len(f.boxes) for f in a] == [len(f.boxes) for f in b]


def test_mean_confidence_empty_frame_is_zero():
    from labeling.records import Frame
    assert Frame("f0", "urban-day").mean_confidence() == 0.0
