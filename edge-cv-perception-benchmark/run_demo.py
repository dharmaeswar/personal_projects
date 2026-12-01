"""End-to-end demo: stereo depth, optical flow, visual odometry, a loop
closure, and the edge-budget profile — the Qualcomm ML/CV role's pipeline
in miniature, on a seeded synthetic scene.

Usage: python run_demo.py
"""

import numpy as np

from cvbench import flow as flow_mod
from cvbench import profile as profile_mod
from cvbench import scene as scene_mod
from cvbench import stereo as stereo_mod
from cvbench import vo as vo_mod

BASELINE = 0.12  # stereo baseline in metres


def stereo_pair(position, points, intensities):
    left = scene_mod.make_camera(position=position)
    right = scene_mod.make_camera(position=(position[0] + BASELINE, position[1], position[2]))
    img_l = scene_mod.render(left, points, intensities)
    img_r = scene_mod.render(right, points, intensities)
    return left, right, img_l, img_r


def main():
    points, intensities = scene_mod.make_scene(n_points=60, seed=7)

    # --- 1. Stereo depth at t0 -------------------------------------------
    left0, right0, img_l0, img_r0 = stereo_pair((0.0, 0.0, 0.0), points, intensities)
    pixels, disparities, depths = stereo_mod.disparity_map(
        img_l0, img_r0, BASELINE, scene_mod.FX)
    uv_true, depth_true = left0.project(points)
    visible = left0.in_frame(uv_true, scene_mod.WIDTH, scene_mod.HEIGHT) & (depth_true > 0)
    # Match estimated depths to ground truth by nearest projected pixel.
    errs = []
    for (u, v), d in zip(pixels, depths):
        dist = np.hypot(uv_true[visible, 0] - u, uv_true[visible, 1] - v)
        errs.append(abs(d - depth_true[visible][int(np.argmin(dist))]))
    mean_err = float(np.mean(errs)) if errs else float("nan")
    print(f"Stereo depth: {len(depths)} blobs matched, mean depth error {mean_err:.3f} m")

    # --- 2. Optical flow between two frames ------------------------------
    left1, _, img_l1, _ = stereo_pair((0.05, 0.0, 0.0), points, intensities)
    uv0, _ = left0.project(points)
    uv1, _ = left1.project(points)
    ok = (left0.in_frame(uv0, scene_mod.WIDTH, scene_mod.HEIGHT)
          & left1.in_frame(uv1, scene_mod.WIDTH, scene_mod.HEIGHT))
    flows = flow_mod.lucas_kanade(img_l0, img_l1, uv0[ok])
    mean_epe, med_epe = flow_mod.endpoint_error(flows, (uv1 - uv0)[ok])
    print(f"Optical flow: {ok.sum()} points tracked, mean endpoint error {mean_epe:.3f} px "
          f"(median {med_epe:.3f} px)")

    # --- 3. Visual odometry ----------------------------------------------
    right1 = scene_mod.make_camera(position=(0.05 + BASELINE, 0.0, 0.0))
    img_r1 = scene_mod.render(right1, points, intensities)
    # Triangulate in each time's own left-camera frame so Kabsch recovers
    # the camera motion (see geometry.rectified_stereo_matrices).
    from cvbench.geometry import rectified_stereo_matrices
    K = left0.K()
    P_l, P_r = rectified_stereo_matrices(K, BASELINE)
    px_l0, disp0, _ = stereo_mod.disparity_map(img_l0, img_r0, BASELINE, scene_mod.FX)
    px_r0 = px_l0 - np.stack([disp0, np.zeros(len(px_l0))], axis=1)
    px_l1, disp1, _ = stereo_mod.disparity_map(img_l1, img_r1, BASELINE, scene_mod.FX)
    px_r1 = px_l1 - np.stack([disp1, np.zeros(len(px_l1))], axis=1)
    # Keep only landmarks seen in both frames, matched by nearest neighbour.
    ia, ib = vo_mod.match_points(px_l0, px_l1, max_dist=5.0)
    R, t, _, _ = vo_mod.odometry_step(
        P_l, P_r, px_l0[ia], px_r0[ia],
        P_l, P_r, px_l1[ib], px_r1[ib])
    print(f"Visual odometry: recovered translation {np.round(t, 4)} m "
          f"(true camera move +0.05 m in x)")

    # --- 4. Loop closure ---------------------------------------------------
    # A short square loop: 5 keyframes, last one back near the first.
    poses = [(0.0, 0.0), (0.5, 0.0), (0.5, 0.5), (0.0, 0.5), (0.02, 0.01)]
    drift = np.array([0.02, 0.01])  # accumulated drift measured at closure
    corrected = vo_mod.correct_loop_drift(poses, loop_index=4, drift=drift)
    raw_err = float(np.hypot(*drift))
    corr_err = float(np.hypot(*(np.array(corrected[4]) - np.array(poses[0]))))
    print(f"SLAM loop closure: raw drift {raw_err:.3f} m -> corrected {corr_err:.3f} m")

    # --- 5. Edge profile ----------------------------------------------------
    report = profile_mod.profile_pipeline()
    print(report.summary())
    print("Demo complete.")


if __name__ == "__main__":
    main()
