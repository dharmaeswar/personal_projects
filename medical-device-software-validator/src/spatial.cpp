// Spatial math implementation: Vec3 helpers live in the header; this file
// holds the Transform and SafeZone operations.
#include "spatial.h"

#include <cmath>

namespace meddev {

namespace {
using Mat3 = std::array<std::array<double, 3>, 3>;

Mat3 multiply(const Mat3& a, const Mat3& b) {
    Mat3 out{};
    for (int i = 0; i < 3; ++i) {
        for (int j = 0; j < 3; ++j) {
            out[i][j] = a[i][0] * b[0][j] + a[i][1] * b[1][j] +
                        a[i][2] * b[2][j];
        }
    }
    return out;
}

Vec3 apply_rotation(const Mat3& r, const Vec3& p) {
    return {r[0][0] * p.x + r[0][1] * p.y + r[0][2] * p.z,
            r[1][0] * p.x + r[1][1] * p.y + r[1][2] * p.z,
            r[2][0] * p.x + r[2][1] * p.y + r[2][2] * p.z};
}

bool near(double a, double b, double tol = 1e-9) {
    return std::fabs(a - b) <= tol;
}
}  // namespace

Transform Transform::identity() { return Transform{}; }

Transform Transform::translation(const Vec3& t) {
    Transform out;
    out.translation_ = t;
    return out;
}

Transform Transform::rotation_x(double radians) {
    Transform out;
    const double c = std::cos(radians);
    const double s = std::sin(radians);
    out.rotation_ = {{{{1.0, 0.0, 0.0}},
                      {{0.0, c, -s}},
                      {{0.0, s, c}}}};
    return out;
}

Transform Transform::rotation_y(double radians) {
    Transform out;
    const double c = std::cos(radians);
    const double s = std::sin(radians);
    out.rotation_ = {{{{c, 0.0, s}},
                      {{0.0, 1.0, 0.0}},
                      {{-s, 0.0, c}}}};
    return out;
}

Transform Transform::rotation_z(double radians) {
    Transform out;
    const double c = std::cos(radians);
    const double s = std::sin(radians);
    out.rotation_ = {{{{c, -s, 0.0}},
                      {{s, c, 0.0}},
                      {{0.0, 0.0, 1.0}}}};
    return out;
}

Transform Transform::compose(const Transform& other) const {
    Transform out;
    out.rotation_ = multiply(rotation_, other.rotation_);
    out.translation_ = apply_rotation(rotation_, other.translation_) + translation_;
    return out;
}

Vec3 Transform::apply(const Vec3& p) const {
    return apply_rotation(rotation_, p) + translation_;
}

Transform Transform::inverse() const {
    Transform out;
    // Transpose of the rotation.
    for (int i = 0; i < 3; ++i) {
        for (int j = 0; j < 3; ++j) {
            out.rotation_[i][j] = rotation_[j][i];
        }
    }
    out.translation_ = apply_rotation(out.rotation_, translation_) * -1.0;
    return out;
}

bool Transform::valid() const {
    // Rows must be unit length and mutually orthogonal.
    for (int i = 0; i < 3; ++i) {
        const Vec3 row{rotation_[i][0], rotation_[i][1], rotation_[i][2]};
        if (!near(norm(row), 1.0)) return false;
        if (!finite(row)) return false;
    }
    for (int i = 0; i < 3; ++i) {
        for (int j = i + 1; j < 3; ++j) {
            const Vec3 a{rotation_[i][0], rotation_[i][1], rotation_[i][2]};
            const Vec3 b{rotation_[j][0], rotation_[j][1], rotation_[j][2]};
            if (!near(dot(a, b), 0.0)) return false;
        }
    }
    return finite(translation_);
}

bool SafeZone::contains(const Vec3& p) const {
    if (!valid() || !finite(p)) return false;
    return distance(p, centre) <= radius_mm;
}

double SafeZone::margin(const Vec3& p) const {
    if (!valid() || !finite(p)) return -1.0;
    return radius_mm - distance(p, centre);
}

}  // namespace meddev
