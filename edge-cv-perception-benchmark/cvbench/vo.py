"""Visual odometry and a small pose-graph SLAM loop-closure demo.

Visual odometry here is landmark based: the same 3D landmarks are
triangulated from a stereo pair at two times, and the relative camera pose
is recovered by rigidly aligning the two point clouds (Kabsch). The SLAM
part keeps keyframe poses, recognises a loop closure when the current
frame's patch descriptors match the first keyframe's, and spreads the
accumulated drift evenly over the keyframes between them.
"""

import numpy as np

from .geometry import kabsch_align, triangulate_many


def estimate_relative_pose(cloud_t0, cloud_t1):
    """Relative motion of the camera between two landmark clouds.

    Returns (R, t): the rotation and translation taking the t0 cloud onto
    the t1 cloud, i.e. the camera's motion expressed in the t0 frame.
    Alignment is robust: after an initial Kabsch fit, landmarks whose
    residual exceeds 0.15 m (bad stereo matches) are dropped and the fit
    is repeated, so a few wrong disparities cannot steer the pose.
    """
    R, t = kabsch_align(cloud_t0, cloud_t1)
    for _ in range(2):
        fitted = (R @ np.asarray(cloud_t0).T).T + t
        resid = np.linalg.norm(fitted - np.asarray(cloud_t1), axis=1)
        keep = resid < 0.15
        if keep.sum() < 6 or keep.all():
            break
        R, t = kabsch_align(np.asarray(cloud_t0)[keep], np.asarray(cloud_t1)[keep])
    return R, t


def odometry_step(P_left0, P_right0, uv_left0, uv_right0,
                  P_left1, P_right1, uv_left1, uv_right1):
    """Triangulate landmarks at two times and recover the relative pose.

    The P matrices must be expressed in each time's own left-camera frame
    (see geometry.rectified_stereo_matrices): the clouds then live in two
    different camera frames and Kabsch alignment recovers the motion.
    """
    cloud0 = triangulate_many(P_left0, P_right0, uv_left0, uv_right0)
    cloud1 = triangulate_many(P_left1, P_right1, uv_left1, uv_right1)
    R, t = estimate_relative_pose(cloud0, cloud1)
    return R, t, cloud0, cloud1


def patch_descriptor(img, uv, size=8):
    """Normalised patch descriptor around a pixel (zero-mean, unit-norm)."""
    half = size // 2
    u, v = int(round(uv[0])), int(round(uv[1]))
    h, w = img.shape
    if not (half <= u < w - half and half <= v < h - half):
        return None
    patch = img[v - half:v + half, u - half:u + half].astype(float).ravel()
    patch = patch - patch.mean()
    n = np.linalg.norm(patch)
    return patch / n if n > 1e-9 else np.zeros_like(patch)


def loop_closure_score(desc_a, desc_b):
    """Mean cosine distance between two matched descriptor sets (0 = same)."""
    ds = [float(1.0 - a @ b) for a, b in zip(desc_a, desc_b) if a is not None and b is not None]
    return float(np.mean(ds)) if ds else 1.0


def match_points(px_a, px_b, max_dist=5.0):
    """Mutual-nearest-neighbour matching between two sets of pixel points.

    Returns index arrays (idx_a, idx_b) of matched pairs. Used to keep the
    same landmark identities across frames for visual odometry.
    """
    a = np.asarray(px_a, float)
    b = np.asarray(px_b, float)
    if len(a) == 0 or len(b) == 0:
        return np.array([], dtype=int), np.array([], dtype=int)
    dist = np.linalg.norm(a[:, None, :] - b[None, :, :], axis=2)
    nearest_b = dist.argmin(axis=1)
    nearest_a = dist.argmin(axis=0)
    idx_a, idx_b = [], []
    for i, j in enumerate(nearest_b):
        if nearest_a[j] == i and dist[i, j] <= max_dist:
            idx_a.append(i)
            idx_b.append(j)
    return np.array(idx_a, dtype=int), np.array(idx_b, dtype=int)


def correct_loop_drift(poses, loop_index, drift):
    """Spread the loop-closure drift evenly over keyframes 0..loop_index.

    poses: list of (x, y) keyframe positions; drift: (dx, dy) error measured
    at the loop closure. The start keyframe is the anchor (no correction);
    the loop frame carries the full drift, so it lands back on the start.
    Returns corrected poses.
    """
    corrected = [np.asarray(p, float) for p in poses]
    if loop_index <= 0:
        return corrected
    for i in range(loop_index + 1):
        corrected[i] = corrected[i] - drift * (i / loop_index)
    return corrected
