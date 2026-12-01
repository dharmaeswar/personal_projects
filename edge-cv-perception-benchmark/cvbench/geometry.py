"""Pinhole camera geometry: projection and DLT triangulation.

All coordinates are in metres. The camera looks down +Z, x right, y down.
Pure NumPy; no OpenCV or PyTorch dependency.
"""

import numpy as np


class PinholeCamera:
    """Simple pinhole camera with known intrinsics."""

    def __init__(self, fx, fy, cx, cy, position=None, rotation=None):
        self.fx = float(fx)
        self.fy = float(fy)
        self.cx = float(cx)
        self.cy = float(cy)
        self.position = np.zeros(3) if position is None else np.asarray(position, float)
        # rotation: 3x3 world->camera rotation; identity means camera axes = world axes.
        self.rotation = np.eye(3) if rotation is None else np.asarray(rotation, float)

    def K(self):
        return np.array([[self.fx, 0.0, self.cx],
                         [0.0, self.fy, self.cy],
                         [0.0, 0.0, 1.0]])

    def projection_matrix(self):
        """3x4 P = K [R | -R t] mapping world points to pixels."""
        Rt = np.hstack([self.rotation, -self.rotation @ self.position.reshape(3, 1)])
        return self.K() @ Rt

    def project(self, points_world):
        """Project Nx3 world points to Nx2 pixel coordinates (and depths)."""
        pts = np.asarray(points_world, float)
        cam = (self.rotation @ (pts - self.position).T).T
        depth = cam[:, 2]
        u = self.fx * cam[:, 0] / depth + self.cx
        v = self.fy * cam[:, 1] / depth + self.cy
        return np.stack([u, v], axis=1), depth

    def in_frame(self, pixels, width, height):
        px = np.asarray(pixels, float)
        return ((px[:, 0] >= 0) & (px[:, 0] < width)
                & (px[:, 1] >= 0) & (px[:, 1] < height))


def triangulate(P1, P2, uv1, uv2):
    """DLT triangulation of one point from two views.

    P1, P2: 3x4 projection matrices; uv1, uv2: pixel coordinates.
    Returns the 3D point (world coordinates).
    """
    A = np.array([
        uv1[0] * P1[2] - P1[0],
        uv1[1] * P1[2] - P1[1],
        uv2[0] * P2[2] - P2[0],
        uv2[1] * P2[2] - P2[1],
    ])
    _, _, Vt = np.linalg.svd(A)
    X = Vt[-1]
    return X[:3] / X[3]


def triangulate_many(P1, P2, uv1, uv2):
    return np.array([triangulate(P1, P2, a, b) for a, b in zip(uv1, uv2)])


def reprojection_error(P, points_3d, pixels):
    """Mean pixel reprojection error of 3D points under projection P."""
    X = np.hstack([np.asarray(points_3d, float), np.ones((len(points_3d), 1))])
    proj = (P @ X.T).T
    uv = proj[:, :2] / proj[:, 2:3]
    return float(np.mean(np.linalg.norm(uv - np.asarray(pixels, float), axis=1)))


def rectified_stereo_matrices(K, baseline):
    """Projection matrices of a rectified stereo pair in the left camera's frame.

    Left camera at the origin, right camera shifted +baseline along x.
    Triangulating with these matrices returns points in the left camera's
    own frame — which is what visual odometry needs: the same landmarks
    triangulated at two times live in two different camera frames, and
    aligning them recovers the camera motion.
    """
    P_left = K @ np.hstack([np.eye(3), np.zeros((3, 1))])
    P_right = K @ np.hstack([np.eye(3), np.array([[-baseline], [0.0], [0.0]])])
    return P_left, P_right


def kabsch_align(src, dst):
    """Rigid transform (R, t) that best aligns src points onto dst points.

    Returns R (3x3), t (3,) so that (R @ src.T).T + t ~= dst.
    """
    src = np.asarray(src, float)
    dst = np.asarray(dst, float)
    cs, cd = src.mean(axis=0), dst.mean(axis=0)
    H = (src - cs).T @ (dst - cd)
    U, _, Vt = np.linalg.svd(H)
    R = Vt.T @ U.T
    if np.linalg.det(R) < 0:  # keep a proper rotation, no reflection
        Vt[-1] *= -1
        R = Vt.T @ U.T
    t = cd - R @ cs
    return R, t
