"""Tests for localization.vehicle_dynamics — bicycle model + frame transforms."""

import math

import pytest

from localization.vehicle_dynamics import (
    BicycleModel,
    body_to_enu,
    enu_to_body,
    enu_to_ned,
    ned_to_enu,
    simulate_drive,
    wrap_angle,
)


def test_straight_drive_moves_along_x():
    model = BicycleModel(wheelbase_m=2.8)
    state = model.step((0.0, 0.0, 0.0, 5.0), steering_rad=0.0, accel_mps2=0.0, dt=1.0)
    assert state == pytest.approx((5.0, 0.0, 0.0, 5.0))


def test_positive_steering_turns_left():
    model = BicycleModel(wheelbase_m=2.8)
    state = model.step((0.0, 0.0, 0.0, 5.0), steering_rad=0.1, accel_mps2=0.0, dt=1.0)
    assert state[2] > 0.0  # yaw increases
    assert state[1] > 0.0  # vehicle moves north while turning left


def test_negative_steering_turns_right():
    model = BicycleModel(wheelbase_m=2.8)
    left = model.step((0.0, 0.0, 0.0, 5.0), steering_rad=0.1, accel_mps2=0.0, dt=1.0)
    right = model.step((0.0, 0.0, 0.0, 5.0), steering_rad=-0.1, accel_mps2=0.0, dt=1.0)
    assert right[2] == pytest.approx(-left[2])
    assert right[1] == pytest.approx(-left[1])


def test_accel_increases_speed_and_braking_decreases_it():
    model = BicycleModel(wheelbase_m=2.8)
    faster = model.step((0.0, 0.0, 0.0, 5.0), 0.0, 2.0, 1.0)
    slower = model.step((0.0, 0.0, 0.0, 5.0), 0.0, -2.0, 1.0)
    assert faster[3] == pytest.approx(7.0)
    assert slower[3] == pytest.approx(3.0)


def test_hard_braking_stops_instead_of_reversing():
    model = BicycleModel(wheelbase_m=2.8)
    state = model.step((0.0, 0.0, 0.0, 2.0), 0.0, -10.0, 1.0)
    assert state[3] == pytest.approx(0.0)
    assert state[0] == pytest.approx(0.0)


def test_zero_dt_returns_state_unchanged():
    model = BicycleModel(wheelbase_m=2.8)
    state = (1.0, 2.0, 0.5, 5.0)
    assert model.step(state, 0.1, 1.0, 0.0) == pytest.approx(state)


def test_negative_dt_raises():
    model = BicycleModel(wheelbase_m=2.8)
    with pytest.raises(ValueError):
        model.step((0.0, 0.0, 0.0, 5.0), 0.0, 0.0, -0.1)


def test_nonpositive_wheelbase_raises():
    with pytest.raises(ValueError):
        BicycleModel(wheelbase_m=0.0)


def test_turn_radius():
    model = BicycleModel(wheelbase_m=2.8)
    assert model.turn_radius(0.0) == math.inf
    assert model.turn_radius(0.1) == pytest.approx(2.8 / math.tan(0.1))


def test_wrap_angle():
    assert wrap_angle(0.0) == pytest.approx(0.0)
    assert wrap_angle(3.0 * math.pi) == pytest.approx(-math.pi)
    assert wrap_angle(-3.0 * math.pi) == pytest.approx(-math.pi)
    assert wrap_angle(math.pi) == pytest.approx(-math.pi)
    assert wrap_angle(0.5) == pytest.approx(0.5)


def test_enu_body_round_trip():
    for yaw in (0.0, 0.3, math.pi / 2, -1.1, math.pi):
        point = (3.0, -2.0)
        assert body_to_enu(enu_to_body(point, yaw), yaw) == pytest.approx(point)


def test_body_to_enu_known_rotation():
    # At yaw=+90 deg the body x-axis points north: body (1, 0) is ENU (0, 1).
    assert body_to_enu((1.0, 0.0), math.pi / 2) == pytest.approx((0.0, 1.0))
    # At yaw=0 the frames coincide.
    assert enu_to_body((2.0, 3.0), 0.0) == pytest.approx((2.0, 3.0))


def test_enu_ned_swap_and_round_trip():
    assert enu_to_ned((3.0, 4.0)) == (4.0, 3.0)
    assert ned_to_enu((4.0, 3.0)) == (3.0, 4.0)
    assert ned_to_enu(enu_to_ned((3.0, 4.0))) == (3.0, 4.0)


def test_simulate_drive_straight():
    model = BicycleModel(wheelbase_m=2.8)
    states = simulate_drive(model, steps=10, dt=0.1, start=(0.0, 0.0, 0.0, 5.0))
    assert len(states) == 11
    assert states[-1] == pytest.approx((5.0, 0.0, 0.0, 5.0))
    xs = [s[0] for s in states]
    assert xs == sorted(xs)  # monotonic forward motion


def test_simulate_drive_with_steering_function():
    model = BicycleModel(wheelbase_m=2.8)
    # Straight for 5 steps, then steer left for 5 steps.
    steering = lambda i: 0.0 if i < 5 else 0.15  # noqa: E731
    states = simulate_drive(model, steps=10, steering_rad=steering, dt=0.1)
    assert states[5][2] == pytest.approx(0.0)
    assert states[-1][2] > 0.0


def test_simulate_drive_turn_radius_matches_circle():
    # Constant steering at constant speed traces a circle of the model's
    # turn radius: after a full turn the vehicle returns near its start.
    model = BicycleModel(wheelbase_m=2.8)
    radius = model.turn_radius(0.2)
    yaw_rate = 5.0 / radius
    period = 2.0 * math.pi / yaw_rate
    dt = 0.05
    steps = int(round(period / dt))
    states = simulate_drive(model, steps=steps, steering_rad=0.2, dt=dt)
    x, y, yaw, _ = states[-1]
    assert math.hypot(x, y) < 1.0  # back near the origin after one circle
    assert abs(wrap_angle(yaw)) < 0.05
