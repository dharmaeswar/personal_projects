"""Synthetic IMU and GNSS measurements from a ground-truth trajectory.

Everything is seeded and synthetic: no real vehicle, sensor, or driving
data. The IMU runs at 100 Hz (gyro + accelerometer with constant bias
and white noise). GNSS position fixes run at 1 Hz with white noise, a
seeded set of gross outliers, and a configurable outage window in which
no fixes arrive at all.
"""

import numpy as np


class Sensors:
    """Generate IMU and GNSS measurements for a Trajectory."""

    def __init__(self, traj, seed=7, gyro_bias=0.002, accel_bias=None,
                 gyro_noise=0.002, accel_noise=0.05, gnss_noise=1.5,
                 gnss_hz=1.0, outlier_prob=0.10, outlier_shift=8.0,
                 outage=(40.0, 48.0)):
        self.rng = np.random.default_rng(seed)
        self.traj = traj
        self.gyro_bias_true = gyro_bias
        self.accel_bias_true = (np.array([0.03, -0.02]) if accel_bias is None
                                else np.asarray(accel_bias, dtype=float))
        self.gyro_noise = gyro_noise
        self.accel_noise = accel_noise
        self.gnss_noise = gnss_noise
        self.outage = outage

        n = traj.n
        # --- IMU at the trajectory rate -----------------------------------
        gyro = traj.yaw_rate + gyro_bias + self.rng.normal(
            0.0, gyro_noise, size=n)
        accel_body = np.array([traj.body_accel(i) for i in range(n)])
        accel = accel_body + self.accel_bias_true + self.rng.normal(
            0.0, accel_noise, size=(n, 2))
        self.imu_t = traj.t.copy()
        self.gyro = gyro
        self.accel = accel

        # --- GNSS at 1 Hz --------------------------------------------------
        step = int(round(1.0 / traj.dt / gnss_hz))
        idx = np.arange(0, n, step)
        gnss_t, gnss_z, gnss_is_outlier = [], [], []
        for i in idx:
            t = traj.t[i]
            if outage[0] <= t < outage[1]:
                continue  # GNSS-denied window: no fix at all
            is_outlier = bool(self.rng.random() < outlier_prob)
            z = traj.pos[i] + self.rng.normal(0.0, gnss_noise, size=2)
            if is_outlier:
                z = z + np.array([outlier_shift, -outlier_shift])
            gnss_t.append(t)
            gnss_z.append(z)
            gnss_is_outlier.append(is_outlier)
        self.gnss_t = np.array(gnss_t)
        self.gnss_z = np.array(gnss_z)
        self.gnss_is_outlier = np.array(gnss_is_outlier)
        self.gnss_idx = np.array([i for i in idx
                                  if not (outage[0] <= traj.t[i] < outage[1])])
