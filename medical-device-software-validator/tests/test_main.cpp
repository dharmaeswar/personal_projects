// Unit tests for the medical-device software validator.
// Dependency-free harness: each CHECK records a pass/fail; the binary exits
// non-zero unless every check passes.
#include <cmath>
#include <cstdint>
#include <iostream>
#include <limits>
#include <string>
#include <vector>

#include "../src/alarms.h"
#include "../src/crc16.h"
#include "../src/defects.h"
#include "../src/parameters.h"
#include "../src/spatial.h"
#include "../src/telemetry.h"

namespace {

using namespace meddev;

int g_passed = 0;
int g_failed = 0;

void check(bool condition, const std::string& name) {
    if (condition) {
        ++g_passed;
    } else {
        ++g_failed;
        std::cout << "FAIL: " << name << "\n";
    }
}

void test_crc16() {
    // Known CRC-16/CCITT-FALSE vector: "123456789" -> 0x29B1.
    const std::string input = "123456789";
    check(crc16_ccitt(reinterpret_cast<const std::uint8_t*>(input.data()),
                      input.size()) == 0x29B1,
          "crc16 known vector 123456789 == 0x29B1");
    check(crc16_ccitt(nullptr, 0) == 0xFFFF, "crc16 empty input == 0xFFFF");
    const std::uint8_t one[1] = {0x00};
    check(crc16_ccitt(one, 1) == 0xE1F0, "crc16 single zero byte == 0xE1F0");
}

void test_telemetry_round_trip() {
    Frame frame{7, 42, {12000, -300, 36}};
    std::vector<std::uint8_t> wire = encode_frame(frame);
    DecodeResult decoded = decode_frame(wire.data(), wire.size(), 42);
    check(decoded.ok(), "telemetry round trip decodes ok");
    check(decoded.frame.device_id == 7, "telemetry device id preserved");
    check(decoded.frame.sequence == 42, "telemetry sequence preserved");
    check(decoded.frame.readings.size() == 3 &&
              decoded.frame.readings[0] == 12000 &&
              decoded.frame.readings[1] == -300 &&
              decoded.frame.readings[2] == 36,
          "telemetry readings preserved incl. negative value");

    // Empty-reading frame.
    Frame empty{3, 1, {}};
    std::vector<std::uint8_t> empty_wire = encode_frame(empty);
    DecodeResult empty_decoded =
        decode_frame(empty_wire.data(), empty_wire.size(), 0);
    check(empty_decoded.ok() && empty_decoded.frame.readings.empty(),
          "telemetry empty frame round trip");
}

void test_telemetry_rejection() {
    Frame frame{7, 5, {100, 200}};
    std::vector<std::uint8_t> wire = encode_frame(frame);

    std::vector<std::uint8_t> corrupted = wire;
    corrupted[4] ^= 0xFF;  // flip a payload byte: CRC must catch it
    DecodeResult bad_crc =
        decode_frame(corrupted.data(), corrupted.size(), 5);
    check(!bad_crc.ok() && bad_crc.error == DecodeError::kBadCrc,
          "telemetry corrupted payload rejected as bad CRC");

    DecodeResult wrong_seq = decode_frame(wire.data(), wire.size(), 6);
    check(!wrong_seq.ok() && wrong_seq.error == DecodeError::kOutOfOrder,
          "telemetry out-of-order sequence rejected");

    DecodeResult short_frame = decode_frame(wire.data(), 3, 0);
    check(!short_frame.ok() && short_frame.error == DecodeError::kTooShort,
          "telemetry truncated frame rejected as too short");

    std::vector<std::uint8_t> truncated = wire;
    truncated.pop_back();  // drop a CRC byte: length no longer matches count
    DecodeResult bad_len =
        decode_frame(truncated.data(), truncated.size(), 0);
    check(!bad_len.ok() &&
              (bad_len.error == DecodeError::kBadCrc ||
               bad_len.error == DecodeError::kBadLength),
          "telemetry frame with dropped byte rejected");
}

void test_parameters() {
    ParameterSpec spec{"tip_temperature", "C", 20, 42, 15, 45};
    check(spec.valid(), "parameter spec bands are consistent");
    check(spec.check(36) == ReadingStatus::kOk, "parameter in-band is OK");
    check(spec.check(20) == ReadingStatus::kOk, "parameter safe-min edge is OK");
    check(spec.check(42) == ReadingStatus::kOk, "parameter safe-max edge is OK");
    check(spec.check(44) == ReadingStatus::kWarning,
          "parameter in warning band is WARNING");
    check(spec.check(15) == ReadingStatus::kWarning,
          "parameter warn-min edge is WARNING");
    check(spec.check(50) == ReadingStatus::kFail,
          "parameter outside warning band is FAIL");
    check(spec.check(10) == ReadingStatus::kFail,
          "parameter below warning band is FAIL");

    ParameterSpec bad{"broken", "x", 10, 5, 0, 20};  // safe_min > safe_max
    check(!bad.valid(), "parameter spec with inverted safe band is invalid");
}

void test_alarms() {
    AlarmEvaluator alarm(
        AlarmRule{"tip_temperature_high", 42.0, 2.0, Severity::kCritical});
    check(!alarm.update(38.0), "alarm quiet below threshold");
    check(!alarm.update(41.9), "alarm quiet just below threshold");
    check(alarm.update(42.0), "alarm trips at threshold");
    check(alarm.update(41.0), "alarm stays latched inside hysteresis band");
    check(!alarm.update(40.0), "alarm clears at threshold minus hysteresis");
    check(!alarm.active(), "alarm inactive after clearing");
    check(alarm.update(45.0), "alarm re-trips after clearing");
    alarm.acknowledge();
    check(!alarm.active(), "acknowledge clears a latched alarm");
}

void test_defects() {
    DefectTracker tracker;
    const int first = tracker.add("CRC failure on frame seq 4", Severity::kWarning);
    const int second =
        tracker.add("Tip temperature outside warning band", Severity::kCritical);
    check(first == 1 && second == 2, "defect ids assigned in order");
    check(tracker.open_count() == 2, "defect tracker counts two open defects");
    check(tracker.open_count(Severity::kCritical) == 1,
          "defect tracker counts one open critical defect");
    check(tracker.open_count(Severity::kInfo) == 0,
          "defect tracker counts zero open info defects");
    check(tracker.resolve(first), "defect resolve succeeds for open defect");
    check(!tracker.resolve(first), "defect resolve fails twice for same id");
    check(!tracker.resolve(999), "defect resolve fails for unknown id");
    check(tracker.open_count() == 1, "defect tracker counts one open defect left");
}

void test_spatial() {
    const double kPi = 3.14159265358979323846;
    // Vector algebra.
    check(norm(Vec3{3.0, 4.0, 0.0}) == 5.0, "spatial 3-4-5 vector norm is 5");
    check(dot(Vec3{1.0, 2.0, 3.0}, Vec3{4.0, 5.0, 6.0}) == 32.0,
          "spatial dot product 1*4+2*5+3*6 is 32");
    const Vec3 crossed = cross(Vec3{1.0, 0.0, 0.0}, Vec3{0.0, 1.0, 0.0});
    check(crossed.x == 0.0 && crossed.y == 0.0 && crossed.z == 1.0,
          "spatial cross of X and Y unit vectors is Z");
    check(distance(Vec3{0.0, 0.0, 0.0}, Vec3{1.0, 2.0, 2.0}) == 3.0,
          "spatial distance between origin and (1,2,2) is 3");
    check(!finite(Vec3{1.0, std::numeric_limits<double>::quiet_NaN(), 0.0}),
          "spatial NaN coordinate is not finite");

    // Transforms.
    const Vec3 p{1.0, 2.0, 3.0};
    check(Transform::identity().apply(p).x == 1.0,
          "spatial identity transform leaves point unchanged");
    const Vec3 moved = Transform::translation(Vec3{10.0, 0.0, -5.0}).apply(p);
    check(moved.x == 11.0 && moved.y == 2.0 && moved.z == -2.0,
          "spatial translation moves point by the offset");
    const Vec3 rotated =
        Transform::rotation_z(kPi / 2.0).apply(Vec3{1.0, 0.0, 0.0});
    check(std::fabs(rotated.x) < 1e-9 && std::fabs(rotated.y - 1.0) < 1e-9 &&
              std::fabs(rotated.z) < 1e-9,
          "spatial 90-degree Z rotation maps X axis onto Y axis");
    const Transform combo = Transform::translation(Vec3{5.0, 0.0, 0.0})
                                .compose(Transform::rotation_z(kPi / 2.0));
    const Vec3 combo_p = combo.apply(Vec3{1.0, 0.0, 0.0});
    check(std::fabs(combo_p.x - 5.0) < 1e-9 &&
              std::fabs(combo_p.y - 1.0) < 1e-9,
          "spatial compose applies rotation first, then translation");
    const Transform t = Transform::translation(Vec3{4.0, -2.0, 7.0})
                            .compose(Transform::rotation_y(kPi / 3.0));
    const Vec3 back = t.inverse().apply(t.apply(p));
    check(std::fabs(back.x - p.x) < 1e-9 && std::fabs(back.y - p.y) < 1e-9 &&
              std::fabs(back.z - p.z) < 1e-9,
          "spatial inverse transform round-trips a point");
    check(Transform::rotation_x(kPi / 4.0).valid() &&
              Transform::rotation_y(kPi / 4.0).valid() &&
              Transform::rotation_z(kPi / 4.0).valid(),
          "spatial factory rotations are valid rigid transforms");

    // Safe zone (haptic boundary).
    const SafeZone zone{{0.0, 0.0, 0.0}, 10.0};
    check(zone.contains(Vec3{6.0, 0.0, 0.0}), "spatial point inside safe zone");
    check(!zone.contains(Vec3{11.0, 0.0, 0.0}),
          "spatial point outside safe zone is rejected");
    check(zone.contains(Vec3{10.0, 0.0, 0.0}),
          "spatial point on the safe-zone boundary counts as inside");
    check(std::fabs(zone.margin(Vec3{6.0, 0.0, 0.0}) - 4.0) < 1e-9,
          "spatial safe-zone margin is radius minus distance");
    check(zone.margin(Vec3{11.0, 0.0, 0.0}) < 0.0,
          "spatial safe-zone margin is negative outside the zone");
    check(!zone.contains(
              Vec3{std::numeric_limits<double>::quiet_NaN(), 0.0, 0.0}),
          "spatial NaN point is never reported inside the safe zone");
    const SafeZone bad_zone{{0.0, 0.0, 0.0}, -5.0};
    check(!bad_zone.valid() && !bad_zone.contains(Vec3{0.0, 0.0, 0.0}),
          "spatial safe zone with negative radius is invalid");
}

}  // namespace

int main() {
    test_crc16();
    test_telemetry_round_trip();
    test_telemetry_rejection();
    test_parameters();
    test_alarms();
    test_defects();
    test_spatial();
    std::cout << g_passed << " passed, " << g_failed << " failed\n";
    return g_failed == 0 ? 0 : 1;
}
