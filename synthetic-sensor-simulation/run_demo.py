"""End-to-end demo: simulate camera, lidar and radar on one scene,
then evaluate the synthetic data for realism and downstream utility.

Usage: python3 run_demo.py [--weather clear|rain|fog] [--seed N]
"""

import argparse

from sensor_sim import Scene, Camera, Lidar, Radar, Weather
from sensor_sim.evaluation import (histogram_gap, detect_and_score,
                                   point_density_by_band)
from sensor_sim.weather import make_rng


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--weather", default="clear",
                        choices=["clear", "rain", "fog"])
    parser.add_argument("--seed", type=int, default=7)
    args = parser.parse_args()

    weather = {"clear": Weather.clear(), "rain": Weather.rain(),
               "fog": Weather.fog()}[args.weather]
    scene = Scene.demo_scene(seed=args.seed)
    rng = make_rng(args.seed)

    camera = Camera(width=64, height=48)
    image, depth = camera.render(scene, weather, rng)
    lit_pixels = sum(1 for row in depth for d in row if d is not None)
    mean_depth = (sum(d for row in depth for d in row if d is not None)
                  / max(lit_pixels, 1))

    lidar = Lidar()
    points = lidar.scan(scene, weather, rng)

    radar = Radar()
    returns = radar.scan(scene, weather, rng)

    print(f"Weather: {args.weather} | seed {args.seed}")
    print(f"Camera: {lit_pixels}/{camera.width * camera.height} pixels "
          f"hit a surface, mean depth {mean_depth:.1f} m")
    print(f"Lidar: {len(points)} points "
          f"({len(lidar.elevation_deg)} elevations x "
          f"{lidar.azimuth_steps} azimuths)")
    print(f"  density by 10 m band: "
          f"{point_density_by_band(points)}")
    print(f"  histogram gap vs reference: {histogram_gap(points):.3f}")
    print(f"Radar: {len(returns)} returns")
    for r in returns:
        print(f"  {r['obj_id']:>11} range {r['range_m']:5.1f} m  "
              f"az {r['azimuth_deg']:6.1f} deg  "
              f"Doppler {r['radial_velocity_m_s']:5.2f} m/s  "
              f"power {r['power']:.3f}")
    score = detect_and_score(points, scene)
    print(f"Downstream detector on synthetic lidar: "
          f"precision {score['precision']}, recall {score['recall']} "
          f"({score['boxes_detected']}/{score['boxes_total']} boxes, "
          f"{score['clusters']} clusters)")


if __name__ == "__main__":
    main()
