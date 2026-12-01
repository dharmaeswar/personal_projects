"""Tests for pinhole geometry: projection, triangulation, Kabsch alignment."""

import numpy as np

from cvbench.geometry import (
    PinholeCamera,
    kabsch_align,
    rectified_stereo_matrices,
    reprojection_error,
    triangulate,
    triangulate_many,
)


def _cam(pos=(0, 0, 0)):
    return PinholeCamera(100.0, 100.0, 80.0, 60.0, position=pos)


def test_projection_round_trip():
    cam = _cam()
    pts = np.array([[0.5, 0.2, 4.0], [-0.3, -0.1, 3.0], [0.0, 0.0, 5.0]])
    uv, depth = cam.project(pts)
    assert np.allclose(depth, [4.0, 3.0, 5.0])
    # Centre point projects to the principal point.
    assert np.allclose(uv[2], [80.0, 60.0])
    # Reprojection of the same points is exact.
    assert reprojection_error(cam.projection_matrix(), pts, uv) < 1e-9


def test_triangulation_recovers_3d_point():
    cam_l = _cam((0, 0, 0))
    cam_r = _cam((0.12, 0, 0))
    pt = np.array([0.4, -0.2, 5.0])
    uv_l, _ = cam_l.project(pt[None, :])
    uv_r, _ = cam_r.project(pt[None, :])
    est = triangulate(cam_l.projection_matrix(), cam_r.projection_matrix(),
                      uv_l[0], uv_r[0])
    assert np.linalg.norm(est - pt) < 1e-6


def test_triangulate_many_matches_single():
    cam_l, cam_r = _cam((0, 0, 0)), _cam((0.12, 0, 0))
    pts = np.array([[0.4, -0.2, 5.0], [-0.5, 0.3, 3.5]])
    uv_l, _ = cam_l.project(pts)
    uv_r, _ = cam_r.project(pts)
    est = triangulate_many(cam_l.projection_matrix(), cam_r.projection_matrix(),
                           uv_l, uv_r)
    assert np.allclose(est, pts, atol=1e-6)


def test_rectified_matrices_give_left_frame_points():
    K = np.array([[100.0, 0, 80.0], [0, 100.0, 60.0], [0, 0, 1.0]])
    P_l, P_r = rectified_stereo_matrices(K, 0.12)
    pt = np.array([0.4, -0.2, 5.0])
    uv_l, _ = _cam((0, 0, 0)).project(pt[None, :])
    uv_r, _ = _cam((0.12, 0, 0)).project(pt[None, :])
    est = triangulate(P_l, P_r, uv_l[0], uv_r[0])
    assert np.allclose(est, pt, atol=1e-6)


def test_kabsch_recovers_known_transform():
    rng = np.random.default_rng(3)
    src = rng.normal(size=(20, 3))
    theta = 0.3
    R_true = np.array([[np.cos(theta), -np.sin(theta), 0],
                       [np.sin(theta), np.cos(theta), 0],
                       [0, 0, 1.0]])
    t_true = np.array([0.5, -0.2, 0.1])
    dst = (R_true @ src.T).T + t_true
    R, t = kabsch_align(src, dst)
    assert np.allclose(R, R_true, atol=1e-9)
    assert np.allclose(t, t_true, atol=1e-9)
    assert np.linalg.det(R) > 0
