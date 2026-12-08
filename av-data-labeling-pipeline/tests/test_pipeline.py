import pytest
from labeling.records import Frame, Box
from labeling.autolabel import route_frame, route_batch
from labeling.active_learning import select_batch, uncertainty
from labeling.autoqa import qa_frame, qa_batch, check_agreement
from labeling.dashboard import dashboard
from labeling.pipeline import run


def _frame(fid, confs, scene="urban-day"):
    boxes = [Box("vehicle", 10 + 20 * i, 10, 80, 50, confidence=c)
             for i, c in enumerate(confs)]
    return Frame(fid, scene, boxes)


def test_high_confidence_frame_auto_accepts():
    route, counts = route_frame(_frame("f1", [0.95, 0.99]))
    assert route == "auto-accept"
    assert counts["auto"] == 2


def test_mid_confidence_frame_goes_to_human_review():
    route, counts = route_frame(_frame("f1", [0.95, 0.80]))
    assert route == "human-review"
    assert counts["review"] == 1


def test_low_confidence_frame_goes_to_human_label():
    route, counts = route_frame(_frame("f1", [0.95, 0.40]))
    assert route == "human-label"


def test_empty_frame_goes_to_human_label():
    route, _ = route_frame(Frame("f0", "urban-day"))
    assert route == "human-label"


def test_route_batch_counts_add_up():
    frames = [_frame("f%d" % i, [0.99]) for i in range(5)]
    frames += [_frame("f%d" % i, [0.50]) for i in range(5, 8)]
    out = route_batch(frames)
    assert sum(out["routes"].values()) == 8
    assert out["routes"]["auto-accept"] == 5
    assert out["routes"]["human-label"] == 3


def test_active_learning_picks_most_uncertain_first():
    frames = [_frame("f1", [0.99]), _frame("f2", [0.60]), _frame("f3", [0.70])]
    picked = select_batch(frames, 1)
    assert [f.frame_id for f in picked] == ["f2"]


def test_active_learning_skips_already_labeled():
    frames = [_frame("f1", [0.60]), _frame("f2", [0.65])]
    picked = select_batch(frames, 2, already_labeled=["f1"])
    assert [f.frame_id for f in picked] == ["f2"]


def test_empty_frame_has_max_uncertainty():
    assert uncertainty(Frame("f0", "urban-day")) == 1.0


def test_qa_passes_clean_frame():
    assert qa_frame(_frame("f1", [0.95]))["passed"] is True


def test_qa_flags_box_outside_frame():
    bad = Frame("f1", "urban-day", [Box("vehicle", 1200, 10, 200, 50)])
    result = qa_frame(bad)
    assert result["passed"] is False
    assert any("outside" in p for p in result["problems"])


def test_qa_flags_duplicate_boxes():
    dup = Frame("f1", "urban-day", [
        Box("vehicle", 10, 10, 100, 50), Box("vehicle", 12, 12, 100, 50)])
    assert qa_frame(dup)["passed"] is False


def test_qa_flags_empty_frame():
    assert qa_frame(Frame("f1", "urban-day"))["passed"] is False


def test_agreement_matches_identical_labelings():
    a = _frame("f1", [0.95])
    assert check_agreement(a, _frame("f1", [0.95])) == []


def test_agreement_flags_missing_box():
    a = _frame("f1", [0.95])
    b = Frame("f1", "urban-day", [])
    assert check_agreement(a, b)


def test_dashboard_time_saved_is_positive_when_autolabel_helps():
    frames = [_frame("f%d" % i, [0.99]) for i in range(10)]
    routing = route_batch(frames)
    qa = qa_batch(frames)
    report = dashboard(frames, routing, qa)
    assert report["time_saved_pct"] == 100.0
    assert report["qa_pass_rate"] == 1.0


def test_pipeline_end_to_end():
    out = run(n_frames=120, seed=7, batch_k=20)
    assert out["dashboard"]["frames"] == 120
    assert out["qa"]["frames"] == 120
    assert out["active_learning"]["frames"] == 20
    assert 0.0 <= out["dashboard"]["auto_accept_rate"] <= 1.0
    assert out["dashboard"]["time_saved_pct"] > 0
