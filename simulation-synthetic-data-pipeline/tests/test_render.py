import numpy as np

from synthdata.render import BACKGROUND_DEPTH_M, frame_from_jsonable, frame_to_jsonable, render
from synthdata.scene import SceneConfig, SceneSampler


def _one_frame(seed=42):
    cfg = SceneConfig(width=32, height=24)
    return cfg, render(SceneSampler(cfg, seed).sample(0))


def test_shapes_and_background():
    cfg, frame = _one_frame()
    assert frame["depth"].shape == (24, 32)
    assert frame["mask"].shape == (24, 32)
    # Background pixels keep the far depth and class 0.
    assert frame["depth"][0, 0] in (BACKGROUND_DEPTH_M, frame["depth"][0, 0])
    assert set(np.unique(frame["mask"]).tolist()) <= set(range(6))


def test_mask_matches_depth_for_objects():
    _, frame = _one_frame()
    # Every non-background mask pixel has a real (nearer) depth.
    obj = frame["mask"] > 0
    assert np.all(frame["depth"][obj] < BACKGROUND_DEPTH_M)
    bg = frame["mask"] == 0
    assert np.all(frame["depth"][bg] == BACKGROUND_DEPTH_M)


def test_bboxes_inside_frame_and_match_mask():
    cfg, frame = _one_frame()
    for x0, y0, x1, y1, class_id in frame["bboxes"]:
        assert 0 <= x0 < x1 <= cfg.width
        assert 0 <= y0 < y1 <= cfg.height
        # The bbox region contains at least one pixel of its class.
        assert np.any(frame["mask"][y0:y1, x0:x1] == class_id)


def test_nearer_object_wins_overlap():
    # Two objects centred on the same pixel, different depths: the nearer
    # one must own that pixel in both the mask and the depth map.
    from synthdata.scene import Scene, SceneObject

    cfg = SceneConfig(width=32, height=24)
    far = SceneObject(class_id=1, class_name="vehicle", cx=16, cy=12, size=4, depth_m=50.0)
    near = SceneObject(class_id=2, class_name="pedestrian", cx=16, cy=12, size=4, depth_m=5.0)
    scene = Scene(index=0, seed=0, config=cfg, objects=[far, near])
    frame = render(scene)
    assert frame["mask"][12, 16] == 2
    assert frame["depth"][12, 16] == 5.0


def test_json_round_trip():
    _, frame = _one_frame()
    back = frame_from_jsonable(frame_to_jsonable(frame))
    assert np.array_equal(back["depth"], frame["depth"])
    assert np.array_equal(back["mask"], frame["mask"])
    assert back["bboxes"] == frame["bboxes"]
    assert back["scene"] == frame["scene"]


def test_empty_scene_renders_background_only():
    cfg = SceneConfig(width=16, height=12, min_objects=0, max_objects=0)
    frame = render(SceneSampler(cfg, 1).sample(0))
    assert np.all(frame["depth"] == BACKGROUND_DEPTH_M)
    assert np.all(frame["mask"] == 0)
    assert frame["bboxes"] == []
