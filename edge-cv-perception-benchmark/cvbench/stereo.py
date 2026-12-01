"""Sparse stereo depth: block-matching disparity along the epipolar line.

The stereo pair is rectified (cameras differ only by a horizontal baseline),
so a point's match in the right image lies on the same row, shifted left by
the disparity. Disparity is recovered with SAD block matching around each
detected blob, then depth = fx * baseline / disparity.
"""

import numpy as np


def _match_blobs(img_ref, img_other, baseline, fx, max_disparity=40,
                 window=7, threshold=0.25, direction=1):
    """Match blobs in img_ref against img_other along the epipolar line.

    ``direction=1`` searches the other image at (u - d, v) (left image as
    reference); ``direction=-1`` searches at (u + d, v) (right image as
    reference). Returns (pixels, disparities, depths) with sub-pixel blob
    centres and sub-pixel (parabola-refined) disparities.
    """
    from .scene import detect_blobs

    h, w = img_ref.shape
    half = window // 2
    blobs = detect_blobs(img_ref, threshold=threshold)
    pixels, disparities, depths = [], [], []
    for (u, v) in blobs:
        cu, cv = int(round(u)), int(round(v))
        if not (half <= cu < w - half and half <= cv < h - half):
            continue
        # Sub-pixel blob centre: intensity-weighted centroid in a 5x5 window.
        win = img_ref[cv - 2:cv + 3, cu - 2:cu + 3]
        ys, xs = np.mgrid[cv - 2:cv + 3, cu - 2:cu + 3]
        wsum = win.sum()
        if wsum > 1e-9:
            u_c = float((win * xs).sum() / wsum)
            v_c = float((win * ys).sum() / wsum)
        else:
            u_c, v_c = u, v
        patch = img_ref[cv - half:cv + half + 1, cu - half:cu + half + 1]
        costs = []
        for d in range(0, max_disparity + 1):
            ru = cu - direction * d
            if ru < half or ru >= w - half:
                break
            cand = img_other[cv - half:cv + half + 1, ru - half:ru + half + 1]
            costs.append(np.abs(patch - cand).sum())
        costs = np.array(costs)
        best_d = int(np.argmin(costs))
        best_cost = costs[best_d]
        if best_d == 0:
            continue
        # Sub-pixel refinement: parabola through the costs around the minimum.
        d_sub = float(best_d)
        if 0 < best_d < len(costs) - 1:
            c0, c1, c2 = costs[best_d - 1], costs[best_d], costs[best_d + 1]
            denom = c0 - 2 * c1 + c2
            if denom > 1e-9:
                d_sub = best_d + float(np.clip(0.5 * (c0 - c2) / denom, -0.5, 0.5))
        d_sub = max(d_sub, 0.5)
        # A real match must look alike; reject flat-background coincidences.
        if best_cost > 0.5 * patch.sum() + 1e-9:
            continue
        pixels.append((u_c, v_c))
        disparities.append(d_sub)
        depths.append(fx * baseline / d_sub)
    return (np.array(pixels) if pixels else np.zeros((0, 2)),
            np.array(disparities), np.array(depths))


def disparity_map(img_left, img_right, baseline, fx, max_disparity=40,
                  window=7, threshold=0.25):
    """Return (pixels, disparities, depths) for matched blobs in the left image.

    Only blob centres are matched, which keeps the matcher fast and avoids
    ambiguous matches on the empty background. A left-right consistency
    check rejects matches that do not agree when the images are swapped:
    the right blob at (u - d, v) must match back to (u, v) within 1 px.
    """
    px_l, disp_l, depth_l = _match_blobs(img_left, img_right, baseline, fx,
                                         max_disparity, window, threshold,
                                         direction=1)
    px_r, disp_r, _ = _match_blobs(img_right, img_left, baseline, fx,
                                   max_disparity, window, threshold,
                                   direction=-1)
    keep_px, keep_disp, keep_depth = [], [], []
    for (u, v), d, dep in zip(px_l, disp_l, depth_l):
        # The right blob for this match sits at (u - d, v); its own match
        # back into the left image must land on (u, v) with the same disparity.
        dist = np.hypot(px_r[:, 0] + disp_r - u, px_r[:, 1] - v) if len(px_r) else np.array([])
        if len(dist) == 0:
            continue
        j = int(np.argmin(dist))
        if dist[j] > 2.0 or abs(disp_r[j] - d) > 1.0:
            continue
        keep_px.append((u, v))
        keep_disp.append(d)
        keep_depth.append(dep)
    return (np.array(keep_px) if keep_px else np.zeros((0, 2)),
            np.array(keep_disp), np.array(keep_depth))


def depth_error(depths_est, depths_true):
    """Mean absolute and median absolute depth error in metres."""
    err = np.abs(np.asarray(depths_est) - np.asarray(depths_true))
    return float(err.mean()), float(np.median(err))
