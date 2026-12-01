"""Tests for stereo depth and Lucas-Kanade optical flow on synthetic scenes."""

import numpy as np

from cvbench import flow as flow_mod
from cvbench import scene as scene_mod
from cvbench import stereo as stereo_mod

BASELINE = 0.12


def _stereo_pair(position):
    left = scene_mod.make_camera(position=position)
    right = scene_mod.make_camera(position=(position[0] + BASELINE,
                                            position[1], position[2]))
    return left, right


def _matched_depth_errors(seed=7):
    points, intensities = scene_mod.make_scene(n_points=60, seed=seed)
    left, right = _stereo_pair((0.0, 0.0, 0.0))
    img_l = scene_mod.render(left, points, intensities)
    img_r = scene_mod.render(right, points, intensities)
    pixels, _, depths = stereo_mod.disparity_map(img_l, img_r, BASELINE, scene_mod.FX)
    uv_true, depth_true = left.project(points)
    visible = left.in_frame(uv_true, scene_mod.WIDTH, scene_mod.HEIGHT) & (depth_true > 0)
    errs = []
    for (u, v), d in zip(pixels, depths):
        dist = np.hypot(uv_true[visible, 0] - u, uv_true[visible, 1] - v)
        errs.append(abs(d - depth_true[visible][int(np.argmin(dist))]))
    return pixels, depths, np.array(errs)


def test_stereo_matches_most_blobs():
    pixels, depths, errs = _matched_depth_errors()
    # At least 40 of the 60 seeded points are visible and matched.
    assert len(depths) >= 40
    assert len(errs) == len(depths)


def test_stereo_depth_error_small():
    _, _, errs = _matched_depth_errors()
    assert errs.mean() < 0.5, f"mean depth error {errs.mean():.3f} m"
    assert np.median(errs) < 0.3, f"median depth error {np.median(errs):.3f} m"


def test_stereo_depths_in_scene_range():
    _, depths, _ = _matched_depth_errors()
    assert depths.min() >= 1.5 and depths.max() <= 9.0


def test_flow_recovers_camera_translation():
    points, intensities = scene_mod.make_scene(n_points=60, seed=7)
    left0 = scene_mod.make_camera(position=(0.0, 0.0, 0.0))
    left1 = scene_mod.make_camera(position=(0.05, 0.0, 0.0))
    img0 = scene_mod.render(left0, points, intensities)
    img1 = scene_mod.render(left1, points, intensities)
    uv0, _ = left0.project(points)
    uv1, _ = left1.project(points)
    ok = (left0.in_frame(uv0, scene_mod.WIDTH, scene_mod.HEIGHT)
          & left1.in_frame(uv1, scene_mod.WIDTH, scene_mod.HEIGHT))
    flows = flow_mod.lucas_kanade(img0, img1, uv0[ok])
    mean_epe, med_epe = flow_mod.endpoint_error(flows, (uv1 - uv0)[ok])
    assert mean_epe < 1.0, f"mean endpoint error {mean_epe:.3f} px"
    assert med_epe < 1.0, f"median endpoint error {med_epe:.3f} px"


def test_flow_zero_for_identical_frames():
    points, intensities = scene_mod.make_scene(n_points=40, seed=11)
    cam = scene_mod.make_camera()
    img = scene_mod.render(cam, points, intensities)
    uv, _ = cam.project(points)
    ok = cam.in_frame(uv, scene_mod.WIDTH, scene_mod.HEIGHT)
    flows = flow_mod.lucas_kanade(img, img, uv[ok])
    assert np.abs(flows).max() < 1e-6
