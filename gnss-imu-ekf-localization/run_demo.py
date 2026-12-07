"""End-to-end demo: 60 s synthetic drive, IMU + GNSS, EKF, smoother.

Prints the localization report: EKF position error vs ground truth,
outage drift, GNSS outlier gating, and the pose-graph smoother's
effect on the 1 Hz node RMSE.
"""

import numpy as np

from localization import (Trajectory, Sensors, run_filter,
                          smooth_positions, summarize, BicycleModel,
                          enu_to_body, enu_to_ned, simulate_drive)


def main(seed=7):
    traj = Trajectory(duration_s=60.0, imu_hz=100.0, speed=5.0)
    sensors = Sensors(traj, seed=seed)
    est_p, est_yaw, ekf, accepted_idx = run_filter(traj, sensors)

    # Smoother nodes: EKF positions at the GNSS epochs (1 Hz), with only
    # the fixes the EKF accepted (outliers gated out) as prior edges.
    node_idx = sensors.gnss_idx
    accepted_pos = np.array([list(node_idx).index(i) for i in accepted_idx])
    smoothed = smooth_positions(est_p[node_idx], sensors.gnss_z[accepted_pos],
                                accepted_pos, w_odom=5.0,
                                w_gnss=1.0 / sensors.gnss_noise)
    report = summarize(traj, sensors, est_p, ekf, smoothed, node_idx)
    node_rmse = float(np.sqrt(np.mean(
        np.sum((est_p[node_idx] - traj.pos[node_idx]) ** 2, axis=1))))

    print("GNSS/IMU error-state EKF localization — demo report (seed %d)" % seed)
    print("Route: 60 s, 5 m/s, straight + constant-rate turn + straight")
    print("IMU 100 Hz (gyro bias %.3f rad/s, accel bias %s m/s^2); "
          "GNSS 1 Hz, sigma %.1f m" % (
              sensors.gyro_bias_true, sensors.accel_bias_true,
              sensors.gnss_noise))
    print("GNSS outage: %.0f-%.0f s (no fixes)" % sensors.outage)
    print("EKF position RMSE: %.3f m | mean %.3f m | p95 %.3f m | "
          "max %.3f m | final %.3f m" % (
              report["rmse_m"], report["mean_m"], report["p95_m"],
              report["max_m"], report["final_m"]))
    print("Worst error inside GNSS outage: %.3f m" % report["outage_max_m"])
    print("GNSS fixes: %d (%d outliers planted) | accepted %d | "
          "rejected %d | mean NIS %.2f" % (
              report["gnss_fixes"], report["gnss_outliers_planted"],
              report["gnss_accepted"], report["gnss_rejected"],
              report["mean_nis"]))
    print("Pose-graph smoother, 1 Hz nodes: EKF RMSE %.3f m -> "
          "smoothed %.3f m (max %.3f m)" % (
              node_rmse, report["smoothed_rmse_m"],
              report["smoothed_max_m"]))

    print("\nVehicle dynamics + frames (bicycle model, wheelbase 2.8 m)")
    model = BicycleModel(wheelbase_m=2.8)
    drive = simulate_drive(model, steps=100, steering_rad=0.1, dt=0.1)
    x, y, yaw, speed = drive[-1]
    print("10 s at 5 m/s, steering 0.1 rad: ends at (%.2f, %.2f) m, "
          "yaw %.3f rad, turn radius %.2f m" % (
              x, y, yaw, model.turn_radius(0.1)))
    print("ENU (3, 4) -> body at yaw 0.5: (%.2f, %.2f); ENU (3, 4) -> NED %s" % (
        enu_to_body((3.0, 4.0), 0.5) + (enu_to_ned((3.0, 4.0)),)))
    return report


if __name__ == "__main__":
    main()
