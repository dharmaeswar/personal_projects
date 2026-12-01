"""Ray geometry helpers: vectors, ray-box and ray-plane intersection.

All rays are (origin, direction) with a unit direction vector. The
slab method gives the nearest hit distance along the ray, or None
when the ray misses. These are the only intersection routines the
sensor models use, so a bug here shows up in every sensor at once
and the tests pin them down first.
"""

import math


def sub(a, b):
    return tuple(x - y for x, y in zip(a, b))


def add(a, b):
    return tuple(x + y for x, y in zip(a, b))


def scale(a, s):
    return tuple(x * s for x in a)


def dot(a, b):
    return sum(x * y for x, y in zip(a, b))


def norm(a):
    return math.sqrt(dot(a, a))


def unit(a):
    n = norm(a)
    if n == 0.0:
        raise ValueError("zero-length direction vector")
    return scale(a, 1.0 / n)


def ray_point(origin, direction, t):
    return add(origin, scale(direction, t))


def ray_box(origin, direction, box):
    """Nearest hit distance t > 0 where the ray enters the box, else None.

    Slab method over the three axes. A ray starting inside the box
    reports the exit distance, which the lidar treats as a hit at t.
    """
    lo, hi = box.min_corner, box.max_corner
    t_min, t_max = 0.0, float("inf")
    for i in range(3):
        d = direction[i]
        if abs(d) < 1e-12:
            if origin[i] < lo[i] or origin[i] > hi[i]:
                return None
            continue
        t1 = (lo[i] - origin[i]) / d
        t2 = (hi[i] - origin[i]) / d
        if t1 > t2:
            t1, t2 = t2, t1
        t_min = max(t_min, t1)
        t_max = min(t_max, t2)
        if t_min > t_max:
            return None
    if t_max <= 0.0:
        return None
    return t_min if t_min > 0.0 else t_max


def ray_plane_z(origin, direction, z):
    """Hit distance to the horizontal plane z, or None if parallel/away."""
    if abs(direction[2]) < 1e-12:
        return None
    t = (z - origin[2]) / direction[2]
    return t if t > 0.0 else None


def face_normal(origin, direction, box, t):
    """Outward normal of the box face hit at distance t (approx)."""
    p = ray_point(origin, direction, t)
    lo, hi = box.min_corner, box.max_corner
    best, best_dist = None, float("inf")
    for i in range(3):
        for bound, sign in ((lo[i], -1.0), (hi[i], 1.0)):
            d = abs(p[i] - bound)
            if d < best_dist:
                best_dist, best = d, tuple(sign if j == i else 0.0
                                           for j in range(3))
    return best
