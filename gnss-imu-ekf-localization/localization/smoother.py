"""Small pose-graph smoother (Gauss-Newton) over EKF position nodes.

Nodes are EKF positions sampled at 1 Hz. Two edge types:
- odometry edges: the relative displacement between consecutive nodes,
  as estimated by the EKF (i.e. the filter's own motion estimate);
- GNSS prior edges: each node's absolute GNSS fix.
Iterating the linearized least-squares system re-balances the nodes
between the odometry chain and the absolute fixes, which trims the
drift the filter accumulates inside a GNSS outage. This is a small
graph-optimization pass in the spirit the JD names, not a full SLAM
backend: there is no loop-closure detection and no landmark map.
"""

import numpy as np


def smooth_positions(ekf_pos, gnss_z, gnss_node_idx, w_odom=1.0,
                     w_gnss=1.0, iterations=5):
    """Gauss-Newton smoothing of 1 Hz position nodes.

    ekf_pos: (N, 2) EKF positions at the node times.
    gnss_z: (M, 2) GNSS fixes aligned with gnss_node_idx rows of ekf_pos.
    Returns (N, 2) smoothed positions.
    """
    x = ekf_pos.copy()
    n = len(x)
    gnss_map = {int(idx): z for idx, z in zip(gnss_node_idx, gnss_z)}
    odom = np.diff(ekf_pos, axis=0)  # fixed relative-motion edges
    for _ in range(iterations):
        # Build the linear system A dx = -r for all residuals.
        rows, rhs = [], []
        # Odometry residuals: (x[i+1] - x[i]) - odom[i].
        for i in range(n - 1):
            for k in range(2):
                row = np.zeros(2 * n)
                row[2 * (i + 1) + k] = w_odom
                row[2 * i + k] = -w_odom
                rows.append(row)
                rhs.append(-w_odom * ((x[i + 1, k] - x[i, k]) - odom[i, k]))
        # GNSS prior residuals: x[i] - z.
        for i, z in gnss_map.items():
            for k in range(2):
                row = np.zeros(2 * n)
                row[2 * i + k] = w_gnss
                rows.append(row)
                rhs.append(-w_gnss * (x[i, k] - z[k]))
        A = np.array(rows)
        b = np.array(rhs)
        dx, *_ = np.linalg.lstsq(A, b, rcond=None)
        x = x + dx.reshape(n, 2)
        if np.max(np.abs(dx)) < 1e-9:
            break
    return x
