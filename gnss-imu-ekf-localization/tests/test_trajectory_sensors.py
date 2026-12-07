"""Tests for the trajectory and sensor models."""

import numpy as np

from localization import Trajectory, Sensors


def test_trajectory_speed_and_shape():
    traj = Trajectory(duration_s=60.0, imu_hz=100.0, speed=5.0)
    assert traj.pos.shape == (6001, 2)
    assert traj.t[-1] == 60.0
    speed = np.linalg.norm(traj.vel, axis=1)
    assert np.allclose(speed, 5.0, atol=1e-9)
    assert np.all(np.isfinite(traj.pos)) and np.all(np.isfinite(traj.acc))


def test_trajectory_turns_once():
    traj = Trajectory()
    # Yaw is flat, rises during the 15-35 s turn, then flat again.
    assert abs(traj.yaw[1000]) < 1e-9  # t = 10 s, still straight
    assert traj.yaw[2000] > 0.5  # t = 20 s, mid-turn
    assert abs(traj.yaw[-1] - 2.0) < 1e-9  # 0.10 rad/s * 20 s = 2 rad
    assert abs(traj.yaw[-1] - traj.yaw[4000]) < 1e-9  # flat after turn


def test_sensors_rates_and_outage():
    traj = Trajectory()
    sensors = Sensors(traj, seed=7)
    assert len(sensors.gyro) == traj.n
    assert len(sensors.accel) == traj.n
    # 61 one-hertz epochs minus the 8 s outage (40-47 s) = 53 fixes.
    assert len(sensors.gnss_z) == 53
    assert not np.any((sensors.gnss_t >= 40.0) & (sensors.gnss_t < 48.0))
    assert sensors.gnss_is_outlier.sum() >= 1  # seed 7 plants outliers


def test_sensors_seeded_determinism():
    traj = Trajectory()
    a = Sensors(traj, seed=7)
    b = Sensors(traj, seed=7)
    assert np.array_equal(a.gyro, b.gyro)
    assert np.array_equal(a.gnss_z, b.gnss_z)
    c = Sensors(traj, seed=8)
    assert not np.array_equal(a.gyro, c.gyro)
