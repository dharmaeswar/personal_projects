from sensor_sim import Scene, Camera, Lidar, Radar, Weather
from sensor_sim.weather import make_rng


def _scene():
    return Scene.demo_scene(seed=7)


def test_camera_renders_full_grid_with_depth():
    image, depth = Camera(width=32, height=24).render(
        _scene(), Weather.clear(), make_rng(7))
    assert len(image) == 24 and all(len(r) == 32 for r in image)
    assert len(depth) == 24 and all(len(r) == 32 for r in depth)
    hits = sum(1 for row in depth for d in row if d is not None)
    assert hits > 100  # ground + boxes cover most of the frame
    assert all(0.0 <= v <= 1.0 for row in image for v in row)


def test_camera_sees_lead_vehicle_face():
    # Some pixel in the frame must hit the lead vehicle's front face
    # (~15.8 m away); the rest is ground, building, or sky.
    _, depth = Camera(width=32, height=24).render(
        _scene(), Weather.clear(), make_rng(7))
    depths = [d for row in depth for d in row if d is not None]
    assert any(14.0 < d < 22.0 for d in depths)


def test_fog_darkens_distant_pixels():
    # Fog multiplies shade by a contrast factor <= 1, so the mean
    # shade can only fall (same seed, same noise draws, same geometry).
    clear_img, _ = Camera(width=32, height=24).render(
        _scene(), Weather.clear(), make_rng(7))
    fog_img, _ = Camera(width=32, height=24).render(
        _scene(), Weather.fog(visibility_m=40.0), make_rng(7))
    mean = lambda img: sum(v for row in img for v in row) / (32 * 24)
    assert mean(fog_img) < mean(clear_img)


def test_lidar_returns_points_with_sane_ranges():
    points = Lidar().scan(_scene(), Weather.clear(), make_rng(7))
    assert len(points) > 50
    assert all(0.0 < p["range_m"] <= 80.0 for p in points)
    assert all(0.0 <= p["intensity"] <= 1.0 for p in points)
    # Every return names a real object or the ground.
    ids = {p["obj_id"] for p in points}
    assert ids <= {"veh-lead", "veh-cross", "ped-1", "bldg-1",
                   "veh-parked", "ground"}


def test_lidar_rain_drops_points():
    clear = Lidar().scan(_scene(), Weather.clear(), make_rng(7))
    rainy = Lidar().scan(_scene(), Weather.rain(mm_h=25.0), make_rng(7))
    assert len(rainy) < len(clear)


def test_radar_reports_doppler_for_moving_vehicle():
    returns = Radar().scan(_scene(), Weather.clear(), make_rng(7))
    by_id = {r["obj_id"]: r for r in returns}
    # Lead vehicle drives away at 6 m/s, straight ahead: Doppler ~+6.
    assert "veh-lead" in by_id
    assert abs(by_id["veh-lead"]["radial_velocity_m_s"] - 6.0) < 0.5
    # Crossing vehicle moves sideways: radial velocity near zero.
    assert abs(by_id["veh-cross"]["radial_velocity_m_s"]) < 1.0
    assert all(0.0 < r["range_m"] <= 120.0 for r in returns)


def test_radar_occlusion_hides_hidden_object():
    # A car parked directly behind a wide wall from the sensor: its
    # centre ray passes through the wall, so it gets no return.
    from sensor_sim.scene import Box
    wall = Box("building", (10.0, 0.0, 2.0), (1.0, 12.0, 4.0),
               obj_id="wall")
    hidden = Box("vehicle", (20.0, 0.0, 1.0), (4.0, 2.0, 1.6),
                 obj_id="hidden-car")
    scene = Scene([wall, hidden])
    returns = Radar().scan(scene, Weather.clear(), make_rng(7))
    ids = {r["obj_id"] for r in returns}
    assert "wall" in ids
    assert "hidden-car" not in ids


def test_dense_demo_scan_detects_all_boxes():
    # Regression: the sparse default grid puts ~1 ray on each box
    # face, so the downstream detector found 0 clusters. The demo's
    # dense scan must resolve every box in the scene.
    from sensor_sim.evaluation import detect_and_score
    lidar = Lidar(azimuth_steps=720,
                  elevation_deg=(-12.0, -10.0, -8.0, -6.0, -4.0,
                                 -2.0, 0.0, 2.0, 4.0, 6.0))
    points = lidar.scan(_scene(), Weather.clear(), make_rng(7))
    score = detect_and_score(points, _scene())
    assert score["boxes_detected"] == score["boxes_total"] == 5
    assert score["precision"] == 1.0
    assert score["recall"] == 1.0
