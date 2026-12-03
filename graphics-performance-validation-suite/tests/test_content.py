import pytest

from graphics_perf_validation.content import make_workload, make_suite, environment


def test_make_workload_light_values():
    w = make_workload("scene-light", "light")
    assert w.triangles == 12_000
    assert w.fragments == 400_000
    assert w.alu_per_fragment == 18
    assert w.bytes == 4_000_000
    assert w.alu_ops == 7_200_000


def test_make_workload_unknown_complexity():
    with pytest.raises(ValueError):
        make_workload("scene-x", "ultra")


def test_make_suite_has_four_workloads():
    suite = make_suite()
    assert [w.name for w in suite] == ["scene-light", "scene-medium", "scene-heavy", "scene-stress"]
    assert [w.complexity for w in suite] == ["light", "medium", "heavy", "stress"]


def test_environment_unknown():
    with pytest.raises(ValueError):
        environment("quantum")


def test_environment_discrete_profile():
    env = environment("discrete")
    assert env["vertex_rate"] == 420_000_000
    assert env["bandwidth_gbs"] == 448.0
