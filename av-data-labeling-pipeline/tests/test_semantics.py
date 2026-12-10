from labeling.records import Box, Frame, make_frames
from labeling.semantics import (
    balanced_slice, class_frequencies, edge_case_score, mine_edge_cases,
    scene_tags, tag_summary,
)


def frame(scene="urban-day", boxes=()):
    return Frame(frame_id="f1", scene=scene, boxes=list(boxes))


def test_tags_flag_vulnerable_and_adverse():
    f = frame("urban-night", [Box("pedestrian", 0, 0, 30, 90, 0.9)])
    tags = scene_tags(f)
    assert "vulnerable-road-users" in tags
    assert "adverse-conditions" in tags and "night" in tags
    assert "small-objects" in tags  # 30x90 < 60x60


def test_tags_flag_occlusion_and_density():
    boxes = [Box("vehicle", 0, 0, 200, 200, 0.95),
             Box("cyclist", 50, 50, 200, 200, 0.6)]
    boxes += [Box("vehicle", 600 + 60 * i, 0, 50, 50, 0.9) for i in range(3)]
    tags = scene_tags(frame(boxes=boxes))
    assert "possible-occlusion" in tags
    assert "dense-scene" in tags
    assert "low-confidence-objects" in tags
    assert "mixed-agent-scene" not in tags  # only 2 classes


def test_empty_frame_tagged_and_scored_visible():
    f = frame()
    assert scene_tags(f) == ["empty-scene"]
    assert edge_case_score(f, {}) == 0.50


def test_rare_low_confidence_scores_above_common_confident():
    freq = {"vehicle": 0.90, "cyclist": 0.05}
    common = frame(boxes=[Box("vehicle", 0, 0, 100, 100, 0.99)])
    rare = frame("suburban-rain", [Box("cyclist", 0, 0, 100, 100, 0.55)])
    assert edge_case_score(rare, freq) > edge_case_score(common, freq)


def test_class_frequencies_sum_to_one():
    freq = class_frequencies(make_frames(40, seed=3))
    assert abs(sum(freq.values()) - 1.0) < 1e-9


def test_mine_edge_cases_sorted_and_tagged():
    mined = mine_edge_cases(make_frames(120, seed=7), k=10)
    assert len(mined) == 10
    scores = [m["score"] for m in mined]
    assert scores == sorted(scores, reverse=True)
    assert all("tags" in m and "scene" in m for m in mined)


def test_balanced_slice_covers_every_scene():
    frames = make_frames(120, seed=7)
    picked = balanced_slice(frames, k=20)
    assert len(picked) == 20
    assert {f.scene for f in picked} == {f.scene for f in frames}
    assert len({f.frame_id for f in picked}) == 20  # no duplicates


def test_tag_summary_counts_frames():
    summary = tag_summary(make_frames(120, seed=7))
    assert summary["adverse-conditions"] == 60  # night + rain scenes
    assert all(0 < v <= 120 for v in summary.values())
