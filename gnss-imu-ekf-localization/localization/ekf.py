"""Error-state Extended Kalman Filter fusing IMU + GNSS.

Nominal state: position (2), velocity (2), yaw, gyro bias, accel bias (2).
Error state (8): dp(2), dv(2), dyaw, dgyro-bias, daccel-bias(2).
The filter propagates on every IMU sample and corrects on each GNSS
fix. A fix whose normalized innovation squared (NIS) exceeds the
chi-square 99% gate for 2 dof (9.21) is rejected as an outlier and
counted, never applied.
"""

import numpy as np

CHI2_2DOF_99 = 9.21


def rot(yaw):
    c, s = np.cos(yaw), np.sin(yaw)
    return np.array([[c, -s], [s, c]])


def skew2():
    """J = dR/dyaw factor: R(yaw) @ J rotates a vector by yaw + 90 deg."""
    return np.array([[0.0, -1.0], [1.0, 0.0]])


class ErrorStateEKF:
    """2-D error-state EKF for GNSS/IMU localization."""

    def __init__(self, p0, v0, yaw0, dt, gnss_noise=1.5,
                 gyro_noise=0.002, accel_noise=0.05,
                 gyro_bias_rw=1e-5, accel_bias_rw=1e-4):
        self.dt = dt
        self.p = np.asarray(p0, dtype=float)
        self.v = np.asarray(v0, dtype=float)
        self.yaw = float(yaw0)
        self.bg = 0.0
        self.ba = np.zeros(2)
        self.P = np.diag([1.0, 1.0, 0.5, 0.5, 0.01, 1e-4, 1e-4, 1e-4])
        self.gnss_noise = gnss_noise
        self.gyro_noise = gyro_noise
        self.accel_noise = accel_noise
        self.gyro_bias_rw = gyro_bias_rw
        self.accel_bias_rw = accel_bias_rw
        self.n_updates = 0
        self.n_rejected = 0
        self.nis_values = []

    def predict(self, accel_body, gyro):
        dt = self.dt
        a_body = np.asarray(accel_body, dtype=float) - self.ba
        w = float(gyro) - self.bg
        R = rot(self.yaw)
        a_world = R @ a_body
        # Nominal propagation (semi-implicit Euler).
        self.v = self.v + a_world * dt
        self.p = self.p + self.v * dt
        self.yaw = self.yaw + w * dt
        # Error-state transition.
        F = np.eye(8)
        F[0:2, 2:4] = np.eye(2) * dt
        F[2:4, 4] = (R @ skew2() @ a_body) * dt
        F[2:4, 6:8] = -R * dt
        F[4, 5] = -dt
        Q = np.diag([
            0.0, 0.0,
            self.accel_noise ** 2 * dt * dt,
            self.accel_noise ** 2 * dt * dt,
            self.gyro_noise ** 2 * dt * dt,
            self.gyro_bias_rw ** 2 * dt,
            self.accel_bias_rw ** 2 * dt,
            self.accel_bias_rw ** 2 * dt,
        ])
        self.P = F @ self.P @ F.T + Q

    def update_gnss(self, z):
        """Apply a GNSS position fix; returns True if accepted."""
        z = np.asarray(z, dtype=float)
        H = np.zeros((2, 8))
        H[0:2, 0:2] = np.eye(2)
        R_mat = np.eye(2) * self.gnss_noise ** 2
        y = z - self.p
        S = H @ self.P @ H.T + R_mat
        nis = float(y @ np.linalg.solve(S, y))
        self.nis_values.append(nis)
        if nis > CHI2_2DOF_99:
            self.n_rejected += 1
            return False
        K = self.P @ H.T @ np.linalg.inv(S)
        dx = K @ y
        # Inject the error state into the nominal state, then reset it.
        self.p = self.p + dx[0:2]
        self.v = self.v + dx[2:4]
        self.yaw = self.yaw + dx[4]
        self.bg = self.bg + dx[5]
        self.ba = self.ba + dx[6:8]
        I_KH = np.eye(8) - K @ H
        self.P = I_KH @ self.P @ I_KH.T + K @ R_mat @ K.T  # Joseph form
        self.n_updates += 1
        return True


def run_filter(traj, sensors):
    """Run the EKF over a full trajectory; returns per-sample estimates."""
    ekf = ErrorStateEKF(traj.pos[0], traj.vel[0], traj.yaw[0], traj.dt,
                        gnss_noise=sensors.gnss_noise,
                        gyro_noise=sensors.gyro_noise,
                        accel_noise=sensors.accel_noise)
    est_p = np.zeros((traj.n, 2))
    est_yaw = np.zeros(traj.n)
    est_p[0] = ekf.p
    est_yaw[0] = ekf.yaw
    gnss_by_idx = {int(i): z for i, z in
                   zip(sensors.gnss_idx, sensors.gnss_z)}
    accepted_idx = []
    if 0 in gnss_by_idx:
        if ekf.update_gnss(gnss_by_idx[0]):
            accepted_idx.append(0)
    for i in range(1, traj.n):
        ekf.predict(sensors.accel[i], sensors.gyro[i])
        if i in gnss_by_idx:
            if ekf.update_gnss(gnss_by_idx[i]):
                accepted_idx.append(i)
        est_p[i] = ekf.p
        est_yaw[i] = ekf.yaw
    return est_p, est_yaw, ekf, accepted_idx
