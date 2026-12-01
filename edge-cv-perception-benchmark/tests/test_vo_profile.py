"""Tests for visual odometry, loop-closure descriptors and the edge profiler."""

import numpy as np

from cvbench import profile as profile_mod
from cvbench import scene as scene_mod
from cvbench import stereo as stereo_mod
from cvbench import vo as vo_mod
from cvbench.geometry import rectified_stereo_matrices

BASELINE = 0.12


def _vo_translation(move_x=0.05, seed=7):
    points, intensities = scene_mod.make_scene(n_points=60, seed=seed)
    left0 = scene_mod.make_camera(position=(0.0, 0.0, 0.0))
    right0 = scene_mod.make_camera(position=(BASELINE, 0.0, 0.0))
    left1 = scene_mod.make_camera(position=(move_x, 0.0, 0.0))
    right1 = scene_mod.make_camera(position=(move_x + BASELINE, 0.0, 0.0))
    img_l0 = scene_mod.render(left0, points, intensities)
    img_r0 = scene_mod.render(right0, points, intensities)
    img_l1 = scene_mod.render(left1, points, intensities)
    img_r1 = scene_mod.render(right1, points, intensities)
    P_l, P_r = rectified_stereo_matrices(left0.K(), BASELINE)
    px_l0, disp0, _ = stereo_mod.disparity_map(img_l0, img_r0, BASELINE, scene_mod.FX)
    px_r0 = px_l0 - np.stack([disp0, np.zeros(len(px_l0))], axis=1)
    px_l1, disp1, _ = stereo_mod.disparity_map(img_l1, img_r1, BASELINE, scene_mod.FX)
    px_r1 = px_l1 - np.stack([disp1, np.zeros(len(px_l1))], axis=1)
    # Keep only landmarks seen in both frames, matched by nearest neighbour.
    ia, ib = vo_mod.match_points(px_l0, px_l1, max_dist=5.0)
    assert len(ia) >= 30, f"only {len(ia)} landmarks matched across frames"
    R, t, _, _ = vo_mod.odometry_step(P_l, P_r, px_l0[ia], px_r0[ia],
                                      P_l, P_r, px_l1[ib], px_r1[ib])
    return R, t


def test_odometry_recovers_translation():
    R, t = _vo_translation(move_x=0.05)
    # The camera moved +0.05 m in x; the recovered transform maps the t0
    # camera frame onto the t1 frame, so its translation is about -0.05.
    assert abs(abs(t[0]) - 0.05) < 0.02, f"recovered translation {t}"
    assert abs(t[1]) < 0.02 and abs(t[2]) < 0.02
    assert np.allclose(R, np.eye(3), atol=0.05)


def test_odometry_zero_motion_is_identity():
    R, t = _vo_translation(move_x=0.0)
    assert np.linalg.norm(t) < 0.01
    assert np.allclose(R, np.eye(3), atol=0.02)


def test_loop_closure_descriptors_match_same_view():
    points, intensities = scene_mod.make_scene(n_points=40, seed=5)
    cam = scene_mod.make_camera()
    img = scene_mod.render(cam, points, intensities)
    uv, _ = cam.project(points)
    ok = cam.in_frame(uv, scene_mod.WIDTH, scene_mod.HEIGHT)
    descs = [vo_mod.patch_descriptor(img, p) for p in uv[ok]]
    score = vo_mod.loop_closure_score(descs, descs)
    assert score < 1e-9


def test_loop_closure_descriptors_match_same_landmark():
    # Same landmark seen from a slightly moved camera: patches stay similar.
    points, intensities = scene_mod.make_scene(n_points=40, seed=5)
    cam0 = scene_mod.make_camera(position=(0.0, 0.0, 0.0))
    cam1 = scene_mod.make_camera(position=(0.05, 0.0, 0.0))
    img0 = scene_mod.render(cam0, points, intensities)
    img1 = scene_mod.render(cam1, points, intensities)
    uv0, _ = cam0.project(points)
    uv1, _ = cam1.project(points)
    ok = (cam0.in_frame(uv0, scene_mod.WIDTH, scene_mod.HEIGHT)
          & cam1.in_frame(uv1, scene_mod.WIDTH, scene_mod.HEIGHT))
    d0 = [vo_mod.patch_descriptor(img0, p) for p in uv0[ok]]
    d1 = [vo_mod.patch_descriptor(img1, p) for p in uv1[ok]]
    score = vo_mod.loop_closure_score(d0, d1)
    assert score < 0.3, f"same landmark should match, score {score}"


def test_loop_closure_descriptors_differ_between_landmarks():
    # Different landmarks have different neighbourhoods, so their
    # descriptors must differ — otherwise loop closure could not tell
    # places apart.
    points, intensities = scene_mod.make_scene(n_points=40, seed=5)
    cam = scene_mod.make_camera()
    img = scene_mod.render(cam, points, intensities)
    uv, _ = cam.project(points)
    ok = cam.in_frame(uv, scene_mod.WIDTH, scene_mod.HEIGHT)
    descs = [vo_mod.patch_descriptor(img, p) for p in uv[ok]]
    shifted = descs[1:] + descs[:1]
    score = vo_mod.loop_closure_score(descs, shifted)
    assert score > 0.05, f"different landmarks should differ, score {score}"


def test_loop_correction_reduces_drift():
    poses = [(0.0, 0.0), (0.5, 0.0), (0.5, 0.5), (0.0, 0.5), (0.02, 0.01)]
    drift = np.array([0.02, 0.01])
    corrected = vo_mod.correct_loop_drift(poses, loop_index=4, drift=drift)
    raw_err = float(np.hypot(*drift))
    corr_err = float(np.hypot(*(np.array(corrected[4]) - np.array(poses[0]))))
    assert corr_err < raw_err
    assert corr_err < 1e-9  # the loop frame lands back on the start
    # Earlier keyframes move less than later ones.
    assert np.linalg.norm(corrected[1] - np.array(poses[1])) < np.linalg.norm(
        corrected[3] - np.array(poses[3]))


def test_profile_default_pipeline_within_budget():
    report = profile_mod.profile_pipeline()
    assert report.total_power_mw > 0
    assert report.peak_memory_bytes > 0
    assert report.bandwidth_gbps > 0
    assert report.within_budget
    assert all(report.checks().values())


def test_profile_flags_oversized_pipeline():
    report = profile_mod.profile_pipeline(width=1920, height=1080,
                                          max_disparity=256, fps=120.0)
    assert not report.checks()["power_within_budget"]


def test_profile_stage_costs_positive():
    stage = profile_mod.stereo_stage(160, 120, 40, 7)
    assert stage.macs > 0 and stage.bytes_moved > 0 and stage.peak_memory_bytes > 0
    assert stage.power_mw > 0
