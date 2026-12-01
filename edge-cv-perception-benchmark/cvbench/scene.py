"""Seeded synthetic 3D scene and grayscale image rendering.

A scene is a set of 3D points with distinct brightnesses. Images are rendered
as sums of Gaussian blobs at the projected pixel locations, so every stage
(stereo, flow, odometry) can be tested against known ground truth.
"""

import numpy as np

from .geometry import PinholeCamera

WIDTH = 320
HEIGHT = 240
FX = FY = 200.0
CX, CY = WIDTH / 2.0, HEIGHT / 2.0


def make_camera(position=(0.0, 0.0, 0.0), rotation=None):
    return PinholeCamera(FX, FY, CX, CY, position=position, rotation=rotation)


def make_scene(n_points=60, seed=7, depth_range=(2.0, 8.0), min_sep_px=12.0):
    """Random 3D points in front of the camera, each with a distinct intensity.

    Points are rejection-sampled so their projections in the reference view
    stay at least ``min_sep_px`` apart: overlapping blobs would corrupt the
    block matcher, and a benchmark scene should have separable landmarks.
    """
    rng = np.random.default_rng(seed)
    ref = make_camera()
    points, intensities, kept_uv = [], [], []
    tries = 0
    while len(points) < n_points and tries < 20000:
        tries += 1
        pt = np.array([rng.uniform(-1.5, 1.5), rng.uniform(-1.0, 1.0),
                       rng.uniform(depth_range[0], depth_range[1])])
        uv, depth = ref.project(pt[None, :])
        if depth[0] <= 0 or not ref.in_frame(uv, WIDTH, HEIGHT)[0]:
            continue
        if any((uv[0, 0] - q[0]) ** 2 + (uv[0, 1] - q[1]) ** 2 < min_sep_px ** 2
               for q in kept_uv):
            continue
        points.append(pt)
        intensities.append(rng.uniform(0.5, 1.0))
        kept_uv.append(uv[0])
    return np.array(points), np.array(intensities)


def render(camera, points, intensities, width=WIDTH, height=HEIGHT, sigma=1.5):
    """Render a grayscale image of Gaussian blobs at the projected points.

    Blobs are evaluated at the true sub-pixel projected centres (the
    Gaussian is sampled at pixel centres), so blob centroids recover the
    projected positions instead of a rounded-pixel approximation.
    """
    img = np.zeros((height, width))
    uv, depth = camera.project(points)
    visible = camera.in_frame(uv, width, height) & (depth > 0)
    radius = int(3 * sigma) + 1
    for (u, v), inten, ok in zip(uv, intensities, visible):
        if not ok:
            continue
        u0, u1 = max(0, int(np.floor(u)) - radius), min(width, int(np.floor(u)) + radius + 1)
        v0, v1 = max(0, int(np.floor(v)) - radius), min(height, int(np.floor(v)) + radius + 1)
        yy, xx = np.mgrid[v0:v1, u0:u1]
        img[v0:v1, u0:u1] += inten * np.exp(-((xx - u) ** 2 + (yy - v) ** 2) / (2 * sigma ** 2))
    return np.clip(img, 0.0, 1.0)


def detect_blobs(img, threshold=0.25):
    """Return pixel coordinates of local maxima above threshold (one per blob)."""
    peaks = []
    padded = np.pad(img, 1)
    for y in range(1, img.shape[0] + 1):
        for x in range(1, img.shape[1] + 1):
            val = padded[y, x]
            if val < threshold:
                continue
            if val == padded[y - 1:y + 2, x - 1:x + 2].max():
                peaks.append((float(x - 1), float(y - 1)))
    # De-duplicate plateaus: keep one peak per 3x3 neighbourhood.
    kept = []
    for p in peaks:
        if all((p[0] - q[0]) ** 2 + (p[1] - q[1]) ** 2 > 9 for q in kept):
            kept.append(p)
    return np.array(kept) if kept else np.zeros((0, 2))
