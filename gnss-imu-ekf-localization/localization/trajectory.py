"""Ground-truth trajectory for the GNSS/IMU localization demo.

A vehicle drives a 60 s route at 5 m/s: straight, a constant-rate turn,
then straight again. Motion is planar (2-D); the IMU model therefore
covers horizontal specific force and yaw rate only, which the README
states plainly. Truth is computed by integrating the velocity profile
at the IMU rate so the simulated IMU and the truth stay consistent.
"""

import numpy as np


class Trajectory:
    """Analytic 2-D ground truth sampled at the IMU rate."""

    def __init__(self, duration_s=60.0, imu_hz=100.0, speed=5.0):
        self.dt = 1.0 / imu_hz
        self.n = int(round(duration_s * imu_hz)) + 1
        self.t = np.arange(self.n) * self.dt
        self.speed = speed
        # Yaw-rate profile: 0 for 15 s, +0.10 rad/s for 20 s, 0 after.
        yaw_rate = np.zeros(self.n)
        yaw_rate[(self.t >= 15.0) & (self.t < 35.0)] = 0.10
        self.yaw_rate = yaw_rate
        yaw = np.cumsum(yaw_rate) * self.dt
        self.yaw = yaw
        # Velocity in the world frame, then position by integration.
        vx = speed * np.cos(yaw)
        vy = speed * np.sin(yaw)
        self.vel = np.column_stack([vx, vy])
        pos = np.zeros((self.n, 2))
        pos[1:] = np.cumsum(0.5 * (self.vel[1:] + self.vel[:-1]), axis=0) * self.dt
        self.pos = pos
        # True world-frame acceleration by finite difference of velocity.
        acc = np.zeros((self.n, 2))
        acc[1:-1] = (self.vel[2:] - self.vel[:-2]) / (2.0 * self.dt)
        acc[0] = (self.vel[1] - self.vel[0]) / self.dt
        acc[-1] = (self.vel[-1] - self.vel[-2]) / self.dt
        self.acc = acc

    def body_accel(self, i):
        """True specific force in the body frame at sample i."""
        c, s = np.cos(self.yaw[i]), np.sin(self.yaw[i])
        rot_t = np.array([[c, s], [-s, c]])  # R(yaw)^T
        return rot_t @ self.acc[i]
