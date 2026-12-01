"""Lucas-Kanade sparse optical flow on synthetic image pairs.

For each tracked point, the flow (du, dv) is solved from the brightness
constancy equation Ix*du + Iy*dv + It = 0 over a small window, iterated a
few times with the window re-centred on the current estimate.
"""

import numpy as np


def _gradients(img):
    gy, gx = np.gradient(img)
    return gx, gy


def lucas_kanade(img0, img1, points, window=7, iterations=3):
    """Track points from img0 to img1. Returns Nx2 flow vectors (du, dv)."""
    gx, gy = _gradients(img0)
    h, w = img0.shape
    half = window // 2
    flows = np.zeros((len(points), 2))
    for i, (u, v) in enumerate(points):
        cu, cv = int(round(u)), int(round(v))
        if not (half <= cu < w - half and half <= cv < h - half):
            continue
        du = dv = 0.0
        for _ in range(iterations):
            tu, tv = cu + int(round(du)), cv + int(round(dv))
            if not (half <= tu < w - half and half <= tv < h - half):
                break
            ys, xs = np.mgrid[cv - half:cv + half + 1, cu - half:cu + half + 1]
            ix = gx[cv - half:cv + half + 1, cu - half:cu + half + 1].ravel()
            iy = gy[cv - half:cv + half + 1, cu - half:cu + half + 1].ravel()
            # Time derivative: img1 sampled at the shifted window minus img0.
            ys2, xs2 = np.mgrid[tv - half:tv + half + 1, tu - half:tu + half + 1]
            it = (img1[tv - half:tv + half + 1, tu - half:tu + half + 1]
                  - img0[cv - half:cv + half + 1, cu - half:cu + half + 1]).ravel()
            A = np.stack([ix, iy], axis=1)
            G = A.T @ A
            if np.linalg.det(G) < 1e-9:
                break
            step = np.linalg.solve(G, -A.T @ it)
            du += step[0]
            dv += step[1]
            if np.hypot(step[0], step[1]) < 1e-3:
                break
        flows[i] = (du, dv)
    return flows


def endpoint_error(flows_est, flows_true):
    """Mean endpoint error in pixels between estimated and true flow."""
    err = np.linalg.norm(np.asarray(flows_est) - np.asarray(flows_true), axis=1)
    return float(err.mean()), float(np.median(err))
