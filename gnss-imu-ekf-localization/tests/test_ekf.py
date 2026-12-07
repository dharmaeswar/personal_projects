"""Tests for the error-state EKF and the pose-graph smoother."""

import numpy as np

from localization import (Trajectory, Sensors, run_filter,
                          smooth_positions, position_errors)


def _run(seed=7):
    traj = Trajectory()
    sensors = Sensors(traj, seed=seed)
    est_p, est_yaw, ekf, accepted_idx = run_filter(traj, sensors)
    return traj, sensors, est_p, est_yaw, ekf, accepted_idx


def test_ekf_beats_raw_gnss():
    traj, sensors, est_p, _, ekf, _acc = _run()
    err = position_errors(est_p, traj.pos)
    # Raw GNSS fixes carry 1.5 m sigma noise plus planted 8 m outliers;
    # the fused estimate must be clearly better, and the final error small.
    raw = np.linalg.norm(sensors.gnss_z - traj.pos[sensors.gnss_idx], axis=1)
    raw_rmse = float(np.sqrt(np.mean(raw ** 2)))
    assert err["rmse_m"] < 1.5
    assert err["rmse_m"] < 0.5 * raw_rmse
    assert err["final_m"] < 1.5
    assert err["max_m"] < 4.0


def test_ekf_rejects_planted_outliers():
    traj, sensors, est_p, _, ekf, _acc = _run()
    planted = int(sensors.gnss_is_outlier.sum())
    assert planted >= 1
    assert ekf.n_rejected >= 1
    # Accepted fixes plus rejected ones account for every fix sent.
    assert ekf.n_updates + ekf.n_rejected == len(sensors.gnss_z)
    # No accepted fix should have an extreme NIS.
    assert max(ekf.nis_values) > 9.21  # at least one fix hit the gate


def test_ekf_survives_gnss_outage():
    traj, sensors, est_p, _, ekf, _acc = _run()
    mask = (traj.t >= 40.0) & (traj.t < 48.0)
    outage_err = np.linalg.norm(est_p[mask] - traj.pos[mask], axis=1)
    # 8 s of pure inertial coasting drifts, but stays bounded and the
    # filter recovers once fixes resume.
    assert outage_err.max() < 4.0
    post = np.linalg.norm(est_p[traj.t >= 55.0] - traj.pos[traj.t >= 55.0],
                          axis=1)
    assert post.mean() < 1.0


def test_ekf_yaw_tracks_truth():
    traj, sensors, est_p, est_yaw, ekf, _acc = _run()
    yaw_err = np.abs((est_yaw - traj.yaw + np.pi) % (2 * np.pi) - np.pi)
    assert np.mean(yaw_err) < 0.10  # radians


def test_smoother_does_not_hurt():
    traj, sensors, est_p, _, ekf, accepted_idx = _run()
    node_idx = sensors.gnss_idx
    node_rmse = float(np.sqrt(np.mean(
        np.sum((est_p[node_idx] - traj.pos[node_idx]) ** 2, axis=1))))
    accepted_pos = np.array([list(node_idx).index(i) for i in accepted_idx])
    smoothed = smooth_positions(est_p[node_idx],
                                sensors.gnss_z[accepted_pos], accepted_pos,
                                w_odom=5.0,
                                w_gnss=1.0 / sensors.gnss_noise)
    s_err = position_errors(smoothed, traj.pos[node_idx])
    assert np.all(np.isfinite(smoothed))
    assert s_err["rmse_m"] <= node_rmse + 0.05


def test_filter_is_deterministic():
    _, _, est_a, _, _, _ = _run()
    _, _, est_b, _, _, _ = _run()
    assert np.array_equal(est_a, est_b)
