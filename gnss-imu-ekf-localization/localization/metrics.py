"""Scoring for the localization run: error vs ground truth."""

import numpy as np


def position_errors(est_p, true_p):
    err = np.linalg.norm(est_p - true_p, axis=1)
    return {
        "rmse_m": float(np.sqrt(np.mean(err ** 2))),
        "mean_m": float(np.mean(err)),
        "max_m": float(np.max(err)),
        "final_m": float(err[-1]),
        "p95_m": float(np.percentile(err, 95)),
    }


def outage_drift(est_p, true_p, t, outage):
    """Worst position error inside the GNSS outage window."""
    mask = (t >= outage[0]) & (t < outage[1])
    err = np.linalg.norm(est_p[mask] - true_p[mask], axis=1)
    return float(np.max(err)) if len(err) else 0.0


def summarize(traj, sensors, est_p, ekf, smoothed_p=None,
              smooth_node_idx=None):
    report = position_errors(est_p, traj.pos)
    report["outage_max_m"] = outage_drift(est_p, traj.pos, traj.t,
                                          sensors.outage)
    report["gnss_fixes"] = int(len(sensors.gnss_z))
    report["gnss_outliers_planted"] = int(np.sum(sensors.gnss_is_outlier))
    report["gnss_accepted"] = ekf.n_updates
    report["gnss_rejected"] = ekf.n_rejected
    report["mean_nis"] = float(np.mean(ekf.nis_values)) if ekf.nis_values else 0.0
    if smoothed_p is not None and smooth_node_idx is not None:
        s_err = position_errors(smoothed_p, traj.pos[smooth_node_idx])
        report["smoothed_rmse_m"] = s_err["rmse_m"]
        report["smoothed_max_m"] = s_err["max_m"]
    return report
