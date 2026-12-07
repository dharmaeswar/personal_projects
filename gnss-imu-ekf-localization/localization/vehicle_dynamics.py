"""Vehicle dynamics and coordinate-frame transforms.

The Senior role adds two things the base EKF project did not model: the
vehicle itself, and the frames its measurements live in.

1. Physics-based vehicle model — a kinematic bicycle model (the standard
   textbook model from the target-tracking / vehicle-dynamics literature,
   converted here from the paper form into tested production-shaped code:
   explicit state, guarded inputs, no hidden globals). State is
   (x, y, yaw, speed) in the ENU plane; inputs are steering angle and
   longitudinal acceleration. It is the model a filter's prediction step
   would use instead of the analytic trajectory.
2. Coordinate transforms — ENU <-> body frame (rotation by yaw) and
   ENU <-> NED (planar swap of east/north), so a fix, a velocity, or a
   sensor reading can be moved between the frames the stack uses without
   silently mixing them up.

Planar (2-D) only, like the rest of the project: no altitude, pitch, or
roll. All motion is synthetic and seeded; no real vehicle data is used.
"""

import math

import numpy as np


def wrap_angle(angle):
    """Wrap an angle to [-pi, pi)."""
    return (angle + math.pi) % (2.0 * math.pi) - math.pi


class BicycleModel:
    """Kinematic bicycle model with wheelbase L.

    yaw_rate = v / L * tan(steering). With zero steering the vehicle
    drives straight; with constant steering it traces a circle of radius
    L / tan(steering).
    """

    def __init__(self, wheelbase_m=2.8):
        if wheelbase_m <= 0:
            raise ValueError("wheelbase must be positive")
        self.wheelbase_m = wheelbase_m

    def turn_radius(self, steering_rad):
        """Turning radius for a steering angle; infinite when straight."""
        if abs(math.tan(steering_rad)) < 1e-12:
            return math.inf
        return self.wheelbase_m / math.tan(steering_rad)

    def step(self, state, steering_rad, accel_mps2, dt):
        """Advance (x, y, yaw, speed) by dt seconds.

        Raises ValueError for a negative step (a zero step returns the
        state unchanged). Speed is clamped at zero: this model has no
        reverse gear, so hard braking stops the vehicle instead of
        driving it backwards.
        """
        if dt < 0:
            raise ValueError("dt must not be negative")
        if dt == 0:
            return tuple(state)
        x, y, yaw, speed = (float(v) for v in state)
        yaw_rate = speed / self.wheelbase_m * math.tan(steering_rad)
        new_yaw = wrap_angle(yaw + yaw_rate * dt)
        new_speed = max(0.0, speed + accel_mps2 * dt)
        new_x = x + new_speed * math.cos(new_yaw) * dt
        new_y = y + new_speed * math.sin(new_yaw) * dt
        return (new_x, new_y, new_yaw, new_speed)


def enu_to_body(point_enu, yaw):
    """Rotate an ENU-frame (east, north) vector into the body frame.

    At yaw=0 the body x-axis points east, so the vector is unchanged; at
    yaw=+90 deg the body x-axis points north, so east becomes body -y.
    """
    c, s = math.cos(yaw), math.sin(yaw)
    rot_t = np.array([[c, s], [-s, c]])  # R(yaw)^T
    return tuple(rot_t @ np.asarray(point_enu, dtype=float))


def body_to_enu(point_body, yaw):
    """Rotate a body-frame vector back into the ENU frame."""
    c, s = math.cos(yaw), math.sin(yaw)
    rot = np.array([[c, -s], [s, c]])  # R(yaw)
    return tuple(rot @ np.asarray(point_body, dtype=float))


def enu_to_ned(point_enu):
    """Planar ENU -> NED: (east, north) becomes (north, east).

    The down component is zero in this 2-D model, so the swap is the
    whole transform; it is written out so the frame change is explicit
    instead of a silent axis swap somewhere in the filter.
    """
    east, north = point_enu
    return (float(north), float(east))


def ned_to_enu(point_ned):
    """Planar NED -> ENU: the inverse of enu_to_ned."""
    north, east = point_ned
    return (float(east), float(north))


def simulate_drive(model, steps, steering_rad=0.0, accel_mps2=0.0,
                   dt=0.1, start=(0.0, 0.0, 0.0, 5.0)):
    """Drive the bicycle model for `steps` steps; returns a list of states.

    `steering_rad` and `accel_mps2` may be constants or callables taking
    the step index, so a drive can mix straight, turning, and braking
    phases without changing the model.
    """
    states = [tuple(float(v) for v in start)]
    state = states[0]
    for i in range(steps):
        steering = steering_rad(i) if callable(steering_rad) else steering_rad
        accel = accel_mps2(i) if callable(accel_mps2) else accel_mps2
        state = model.step(state, steering, accel, dt)
        states.append(state)
    return states
