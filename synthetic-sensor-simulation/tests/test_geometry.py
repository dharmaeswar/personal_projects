import math

from sensor_sim.geometry import ray_box, ray_plane_z, unit
from sensor_sim.scene import Box, Scene


def test_ray_box_hits_front_face():
    box = Box("vehicle", (10.0, 0.0, 1.0), (4.0, 2.0, 2.0))
    t = ray_box((0.0, 0.0, 1.0), unit((1.0, 0.0, 0.0)), box)
    assert t is not None and abs(t - 8.0) < 1e-9


def test_ray_box_misses_to_the_side():
    box = Box("vehicle", (10.0, 5.0, 1.0), (4.0, 2.0, 2.0))
    assert ray_box((0.0, 0.0, 1.0), unit((1.0, 0.0, 0.0)), box) is None


def test_ray_box_misses_behind():
    box = Box("vehicle", (-10.0, 0.0, 1.0), (4.0, 2.0, 2.0))
    assert ray_box((0.0, 0.0, 1.0), unit((1.0, 0.0, 0.0)), box) is None


def test_ray_box_parallel_axis_outside_slab():
    box = Box("vehicle", (10.0, 5.0, 1.0), (4.0, 2.0, 2.0))
    assert ray_box((0.0, 0.0, 1.0), unit((0.0, 0.0, -1.0)), box) is None


def test_ray_plane_z_downward():
    t = ray_plane_z((0.0, 0.0, 1.5), unit((1.0, 0.0, -0.5)), 0.0)
    assert t is not None and t > 0


def test_ray_plane_z_upward_is_none():
    assert ray_plane_z((0.0, 0.0, 1.5), unit((1.0, 0.0, 0.5)), 0.0) is None


def test_demo_scene_has_five_boxes():
    scene = Scene.demo_scene(seed=7)
    assert len(scene.boxes) == 5
    labels = {b.obj_id for b in scene.boxes}
    assert labels == {"veh-lead", "veh-cross", "ped-1", "bldg-1",
                      "veh-parked"}
