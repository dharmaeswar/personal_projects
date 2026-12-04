// Spatial math for robotic-assisted surgery: 3D vectors, rigid-body
// transforms between coordinate frames (robot base, CT plan, tool tip),
// and a spherical safe-zone check of the kind a haptic boundary uses
// (AccuStop-style: the tool must stay inside the planned volume).
// All inputs are validated: non-finite coordinates are rejected, never
// silently propagated into a transform or a boundary decision.
#pragma once
#include <array>
#include <cmath>

namespace meddev {

struct Vec3 {
    double x = 0.0;
    double y = 0.0;
    double z = 0.0;
};

inline Vec3 operator+(const Vec3& a, const Vec3& b) {
    return {a.x + b.x, a.y + b.y, a.z + b.z};
}
inline Vec3 operator-(const Vec3& a, const Vec3& b) {
    return {a.x - b.x, a.y - b.y, a.z - b.z};
}
inline Vec3 operator*(const Vec3& a, double s) {
    return {a.x * s, a.y * s, a.z * s};
}
inline double dot(const Vec3& a, const Vec3& b) {
    return a.x * b.x + a.y * b.y + a.z * b.z;
}
inline Vec3 cross(const Vec3& a, const Vec3& b) {
    return {a.y * b.z - a.z * b.y, a.z * b.x - a.x * b.z,
            a.x * b.y - a.y * b.x};
}
inline double norm(const Vec3& a) { return std::sqrt(dot(a, a)); }
inline double distance(const Vec3& a, const Vec3& b) {
    return norm(a - b);
}
// True only when every coordinate is a finite number.
inline bool finite(const Vec3& a) {
    return std::isfinite(a.x) && std::isfinite(a.y) && std::isfinite(a.z);
}

// Rigid-body transform: a 3x3 rotation plus a translation, applied as
// p' = R * p + t. Stores the rotation row-major.
class Transform {
public:
    static Transform identity();
    static Transform translation(const Vec3& t);
    static Transform rotation_x(double radians);
    static Transform rotation_y(double radians);
    static Transform rotation_z(double radians);

    // Applies `other` first, then this transform.
    Transform compose(const Transform& other) const;
    Vec3 apply(const Vec3& p) const;
    // Inverse of a rigid transform: R^T and -R^T * t. Valid only for a
    // rotation matrix; the factories above always produce one.
    Transform inverse() const;
    bool valid() const;  // rotation rows are unit length and mutually orthogonal

private:
    std::array<std::array<double, 3>, 3> rotation_ = {{
        {{1.0, 0.0, 0.0}},
        {{0.0, 1.0, 0.0}},
        {{0.0, 0.0, 1.0}},
    }};
    Vec3 translation_ = {};
};

// Spherical safe zone around a planned target point: the tool tip must stay
// inside it. margin() is the signed distance to the boundary, positive
// inside, negative outside, so callers can warn before the boundary is hit.
struct SafeZone {
    Vec3 centre = {};
    double radius_mm = 0.0;

    bool valid() const { return finite(centre) && radius_mm > 0.0; }
    // False for non-finite points and for invalid zones: never report a bad
    // input as safely inside.
    bool contains(const Vec3& p) const;
    double margin(const Vec3& p) const;
};

}  // namespace meddev
