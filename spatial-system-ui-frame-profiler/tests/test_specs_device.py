"""Tests for the Specs device-side delivery and glasses budgets."""

import pytest

from spatial_ui.geometry import Panel, Vec3
from spatial_ui.layout import Scene
from spatial_ui.specs_device import (
    SpecsFeature,
    deliver_feature,
    specs_profile,
)

BUDGETS = {"device": 8.0, "mobile": 10.0, "cloud": 30.0}


def _scene():
    scene = Scene(name="specs-home")
    scene.add(Panel("home", Vec3(0.0, 0.0, -1.5), 0.8, 0.5))
    scene.add(Panel("chat", Vec3(0.6, -0.1, -1.5), 0.5, 0.4))
    return scene


def test_clean_delivery_within_budget():
    feature = SpecsFeature("lens-place", "Place a Lens in the room")
    report = deliver_feature(feature, BUDGETS)
    assert report.delivered is True
    assert report.cloud_attempts == 1
    assert report.backoff_ms == 0.0
    assert report.total_ms == pytest.approx(4.0 + 3.0 + 12.0)
    assert report.motion_to_photon_ms == pytest.approx(4.0 / 2.0 + 4.0)


def test_one_cloud_failure_retries_and_delivers():
    feature = SpecsFeature("lens-place", "Place a Lens in the room")
    report = deliver_feature(feature, BUDGETS, cloud_failures=1)
    assert report.delivered is True
    assert report.cloud_attempts == 2
    assert report.cloud_ms == pytest.approx(24.0)
    assert report.backoff_ms == pytest.approx(50.0)


def test_retries_exhausted_fails_delivery():
    feature = SpecsFeature("lens-place", "Place a Lens in the room", max_retries=2)
    report = deliver_feature(feature, BUDGETS, cloud_failures=5)
    assert report.delivered is False
    assert report.cloud_attempts == 3  # initial try + 2 retries
    assert report.backoff_ms == pytest.approx(100.0)


def test_device_over_budget_fails_delivery():
    feature = SpecsFeature("heavy-lens", "Heavy Lens", device_cost_ms=20.0)
    report = deliver_feature(feature, BUDGETS)
    assert report.within_budget is False
    assert report.delivered is False


def test_missing_surface_budget_rejected():
    feature = SpecsFeature("lens-place", "Place a Lens in the room")
    with pytest.raises(ValueError):
        deliver_feature(feature, {"device": 8.0, "mobile": 10.0})


def test_negative_cost_rejected():
    with pytest.raises(ValueError):
        SpecsFeature("bad", "Bad", device_cost_ms=-1.0)


def test_negative_cloud_failures_rejected():
    feature = SpecsFeature("lens-place", "Place a Lens in the room")
    with pytest.raises(ValueError):
        deliver_feature(feature, BUDGETS, cloud_failures=-1)


def test_report_summary_rounds():
    feature = SpecsFeature("lens-place", "Place a Lens in the room")
    summary = deliver_feature(feature, BUDGETS).summary()
    assert summary["feature_id"] == "lens-place"
    assert summary["delivered"] is True
    assert summary["total_ms"] == 19.0


def test_specs_profile_60hz_fits_small_scene():
    stats = specs_profile(_scene(), hz=60, frames=60)
    assert stats.budget_ms == pytest.approx(1000.0 / 60)
    assert stats.fits_budget is True
    assert stats.over_budget_frames == 0
    assert stats.mean_power_w < 2.5


def test_specs_profile_90hz_tighter_budget():
    stats60 = specs_profile(_scene(), hz=60, frames=60)
    stats90 = specs_profile(_scene(), hz=90, frames=60)
    assert stats90.budget_ms < stats60.budget_ms
    assert stats90.mean_frame_ms == pytest.approx(stats60.mean_frame_ms)


def test_specs_profile_many_panels_over_power_budget():
    scene = Scene(name="crowded")
    for i in range(12):
        scene.add(Panel(f"p{i}", Vec3(i * 0.2 - 1.0, 0.0, -1.5), 0.8, 0.5))
    stats = specs_profile(scene, hz=60, frames=60)
    assert stats.mean_power_w > 2.5  # 1.2 + 12*0.25 > 2.5 W thermal limit
    assert stats.fits_budget is False


def test_specs_profile_bad_hz_rejected():
    with pytest.raises(ValueError):
        specs_profile(_scene(), hz=75)


def test_specs_profile_zero_frames_rejected():
    with pytest.raises(ValueError):
        specs_profile(_scene(), hz=60, frames=0)
