import pytest

from synthdata.scene import CLASSES, SceneConfig, SceneSampler


def test_same_seed_same_scenes():
    cfg = SceneConfig()
    a = SceneSampler(cfg, 7).sample_many(10)
    b = SceneSampler(cfg, 7).sample_many(10)
    assert [s.to_dict() for s in a] == [s.to_dict() for s in b]


def test_different_seed_different_scenes():
    cfg = SceneConfig()
    a = SceneSampler(cfg, 7).sample_many(10)
    b = SceneSampler(cfg, 8).sample_many(10)
    assert [s.to_dict() for s in a] != [s.to_dict() for s in b]


def test_objects_within_frame_and_depth_range():
    cfg = SceneConfig(width=64, height=48, min_depth_m=2.0, max_depth_m=60.0)
    for scene in SceneSampler(cfg, 3).sample_many(20):
        for obj in scene.objects:
            assert 0 <= obj.cx <= cfg.width
            assert 0 <= obj.cy <= cfg.height
            assert 2.0 <= obj.depth_m <= 60.0
            assert obj.class_name in CLASSES[1:]
            assert obj.class_id == CLASSES.index(obj.class_name)


def test_objects_sorted_far_to_near():
    cfg = SceneConfig()
    for scene in SceneSampler(cfg, 11).sample_many(20):
        depths = [o.depth_m for o in scene.objects]
        assert depths == sorted(depths, reverse=True)


def test_fixed_weather_and_lighting_respected():
    cfg = SceneConfig(weather="rain", lighting="night")
    for scene in SceneSampler(cfg, 5).sample_many(5):
        assert scene.weather == "rain"
        assert scene.lighting == "night"


def test_invalid_config_rejected():
    with pytest.raises(ValueError):
        SceneConfig(width=0).validate()
    with pytest.raises(ValueError):
        SceneConfig(min_objects=5, max_objects=2).validate()
    with pytest.raises(ValueError):
        SceneConfig(weather="snow").validate()
    with pytest.raises(ValueError):
        SceneConfig(min_depth_m=10.0, max_depth_m=5.0).validate()


def test_zero_scenes_ok():
    assert SceneSampler(SceneConfig(), 1).sample_many(0) == []
