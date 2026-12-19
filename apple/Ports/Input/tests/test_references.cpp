// Host equivalence tests against reference copies of the code the Input
// module replaces: NOLF2's IOSGyroLook / IOSStickDirections / IOSStickRuns /
// IOSAnalogLook / IOSRawMouseDelta / IOSPointerButtons (nolf2-ios
// runtime/kernel/src/sys/ios/ios_touch_input.h, ios_pointer_buttons.h) and
// NOLF's AppleGyroCalibration (nolf-ios apple/AppleGyroInput.h).
#include "CUGyroLook.h"
#include "CUInputMath.h"
#include "cu_test.h"

#include <algorithm>
#include <cmath>
#include <optional>

namespace ref {
struct Point { double x, y; };

enum class IOSMotionFrame { View, UpsideDown, LandscapeLeft, LandscapeRight };

inline Point IOSGyroLook(double x, double y, double elapsed, IOSMotionFrame frame, double sensitivity) {
    if (!(elapsed > 0 && elapsed <= .1 && sensitivity > 0) ||
        !std::isfinite(x) || !std::isfinite(y) || !std::isfinite(sensitivity)) return {0, 0};
    Point rate{x, y};
    switch (frame) {
        case IOSMotionFrame::View: break;
        case IOSMotionFrame::UpsideDown: rate = {-x, -y}; break;
        case IOSMotionFrame::LandscapeLeft: rate = {y, -x}; break;
        case IOSMotionFrame::LandscapeRight: rate = {-y, x}; break;
    }
    const auto filtered = [](double r) { return std::copysign(std::fmax(0., std::fabs(r) - .012), r); };
    const double scale = -elapsed * 180 * std::fmin(4., sensitivity);
    return {scale * filtered(rate.y), scale * filtered(rate.x)};
}

inline unsigned IOSStickDirections(float x, float y, float deadZone) {
    const float length = std::hypot(x, y);
    if (length <= deadZone) return 0;
    const float threshold = length * .38f;
    return (x < -threshold ? 1u : x > threshold ? 2u : 0u) | (y > threshold ? 4u : y < -threshold ? 8u : 0u);
}

inline bool IOSStickRuns(float x, float y, bool wasRunning) {
    return std::hypot(x, y) >= (wasRunning ? .55f : .65f);
}

inline Point IOSAnalogLook(float x, float y, float deadZone) {
    const float length = std::hypot(x, y);
    if (length <= deadZone) return {0, 0};
    const float scale = (std::min(1.f, length) - deadZone) / ((1 - deadZone) * length);
    return {x * scale, y * scale};
}

enum class IOSMouseAxes { Normal, FoldedPortrait, FoldedPortraitUpsideDown };
inline Point IOSRawMouseDelta(double x, double y, IOSMouseAxes axes) {
    switch (axes) {
        case IOSMouseAxes::FoldedPortrait: return {-y, -x};
        case IOSMouseAxes::FoldedPortraitUpsideDown: return {y, x};
        case IOSMouseAxes::Normal: return {x, -y};
    }
    return {0, 0};
}

struct IOSPointerButtons {
    static constexpr unsigned count = 3;
    const void *contact[count]{};
    unsigned rawButtons = 0;
    unsigned begin(const void *touch, unsigned mask) {
        unsigned pressed = 0;
        for (unsigned i = 0; i < count; ++i) {
            const unsigned bit = 1u << i;
            if ((mask & bit) && !(rawButtons & bit) && !contact[i]) { contact[i] = touch; pressed |= bit; }
        }
        return pressed;
    }
    unsigned end(const void *touch) {
        unsigned released = 0;
        for (unsigned i = 0; i < count; ++i)
            if (contact[i] == touch) { contact[i] = nullptr; released |= 1u << i; }
        return released;
    }
    void useRaw(unsigned i) { rawButtons |= 1u << i; contact[i] = nullptr; }
};

enum class AppleGyroOrientation { Unknown, Portrait, PortraitUpsideDown, LandscapeLeft, LandscapeRight };
struct AppleGyroRates { double x = 0, y = 0, z = 0; };
struct AppleGyroLook { float yawRate, pitchRate, seconds; };
class AppleGyroCalibration {
public:
    void Reset(AppleGyroOrientation orientation, double now) { *this = {}; screen = orientation; previousTime = now; }
    std::optional<AppleGyroLook> Sample(AppleGyroRates rate, double timestamp, double now) {
        constexpr double maximumGap = .1;
        if (screen == AppleGyroOrientation::Unknown || !std::isfinite(timestamp) || !std::isfinite(now) ||
            timestamp <= previousTime || timestamp > now || now - timestamp > maximumGap ||
            !(std::hypot(rate.x, rate.y, rate.z) <= 100))
            return std::nullopt;
        const double elapsed = timestamp - previousTime;
        previousTime = timestamp;
        if (elapsed > maximumGap) { bias.reset(); stationaryCount = 0; }
        if (!bias) { Calibrate(rate, timestamp); return std::nullopt; }
        const auto x = static_cast<float>(rate.x - bias->x);
        const auto y = static_cast<float>(rate.y - bias->y);
        const auto dt = static_cast<float>(elapsed);
        switch (screen) {
        case AppleGyroOrientation::Portrait:           return AppleGyroLook{-y, -x, dt};
        case AppleGyroOrientation::PortraitUpsideDown: return AppleGyroLook{ y,  x, dt};
        case AppleGyroOrientation::LandscapeLeft:      return AppleGyroLook{ x, -y, dt};
        case AppleGyroOrientation::LandscapeRight:     return AppleGyroLook{-x,  y, dt};
        case AppleGyroOrientation::Unknown:            return std::nullopt;
        }
        return std::nullopt;
    }
private:
    AppleGyroOrientation screen = AppleGyroOrientation::Unknown;
    double previousTime = 0, stationarySince = 0;
    unsigned stationaryCount = 0;
    AppleGyroRates reference, total;
    std::optional<AppleGyroRates> bias;
    void Calibrate(AppleGyroRates rate, double timestamp) {
        constexpr double stationaryLimit = .1, stability = .035, calibrationTime = .25;
        if (std::hypot(rate.x, rate.y, rate.z) > stationaryLimit) { stationaryCount = 0; return; }
        if (!stationaryCount || std::hypot(rate.x - reference.x, rate.y - reference.y, rate.z - reference.z) > stability) {
            stationarySince = timestamp; stationaryCount = 0; reference = rate; total = {};
        }
        total.x += rate.x; total.y += rate.y; total.z += rate.z;
        ++stationaryCount;
        if (stationaryCount >= 8 && timestamp - stationarySince >= calibrationTime)
            bias = AppleGyroRates{total.x / stationaryCount, total.y / stationaryCount, total.z / stationaryCount};
    }
};
} // namespace ref

static void test_nolf2_gyro_look() {
    const ref::IOSMotionFrame frames[] = {ref::IOSMotionFrame::View, ref::IOSMotionFrame::UpsideDown,
                                          ref::IOSMotionFrame::LandscapeLeft, ref::IOSMotionFrame::LandscapeRight};
    const cu_gyro_frame cuFrames[] = {CU_GYRO_FRAME_VIEW, CU_GYRO_FRAME_UPSIDE_DOWN, CU_GYRO_FRAME_LANDSCAPE_LEFT,
                                      CU_GYRO_FRAME_LANDSCAPE_RIGHT};
    cu_gyro_config config;
    cu_gyro_config_default(&config);
    for (int i = 0; i < 40000; ++i) {
        const double x = cu_test_random(-3, 3) * (i % 5 == 0 ? .01 : 1);
        const double y = cu_test_random(-3, 3) * (i % 7 == 0 ? .01 : 1);
        const double z = cu_test_random(-3, 3);
        const double elapsed = i % 13 == 0 ? cu_test_random(-.01, .15) : cu_test_random(0, .034);
        const double sensitivity = i % 17 == 0 ? cu_test_random(-1, 6) : cu_test_random(.25, 2.5);
        const unsigned f = (unsigned)i % 4;
        const ref::Point expected = ref::IOSGyroLook(x, y, elapsed, frames[f], sensitivity);
        const double rate[3] = {x, y, z};
        cu_gyro_look look;
        cu_gyro_look_rates(&config, rate, nullptr, cuFrames[f], elapsed, sensitivity, &look);
        // Same operations in a different association: within an ulp or two.
        CU_CHECK_NEAR(look.dx, expected.x, 1e-12 * (1 + std::fabs(expected.x)));
        CU_CHECK_NEAR(look.dy, expected.y, 1e-12 * (1 + std::fabs(expected.y)));
    }
}

static void test_nolf_calibration() {
    const ref::AppleGyroOrientation orientations[] = {
        ref::AppleGyroOrientation::Portrait, ref::AppleGyroOrientation::PortraitUpsideDown,
        ref::AppleGyroOrientation::LandscapeLeft, ref::AppleGyroOrientation::LandscapeRight};
    const cu_gyro_frame frames[] = {CU_GYRO_FRAME_VIEW, CU_GYRO_FRAME_UPSIDE_DOWN, CU_GYRO_FRAME_LANDSCAPE_LEFT,
                                    CU_GYRO_FRAME_LANDSCAPE_RIGHT};
    cu_gyro_config config;
    cu_gyro_config_calibrated(&config);
    int produced = 0;
    for (int run = 0; run < 40; ++run) {
        ref::AppleGyroCalibration reference;
        cu_gyro_state state;
        double now = 100 + run;
        reference.Reset(orientations[run % 4], now);
        cu_gyro_reset(&state, now);
        const double bias[3] = {cu_test_random(-.03, .03), cu_test_random(-.03, .03), cu_test_random(-.03, .03)};
        double t = now;
        for (int i = 0; i < 400; ++i) {
            t += i % 97 == 96 ? .2 : 1. / 60 + cu_test_random(-.002, .002); // Occasional gap.
            now = t + (i % 53 == 0 ? .2 : cu_test_random(0, .01));          // Occasional stale sample.
            const bool still = i < 60 || (i % 120) < 30;
            double rate[3];
            for (int k = 0; k < 3; ++k)
                rate[k] = bias[k] + (still ? cu_test_random(-.004, .004) : cu_test_random(-2, 2));
            if (i % 71 == 0) rate[1] = 150; // Implausible spike.
            const auto expected = reference.Sample({rate[0], rate[1], rate[2]}, t, now);
            const cu_gyro_sample sample = {{rate[0], rate[1], rate[2]}, {0, 0, 0}, false, t};
            cu_gyro_look look;
            const bool ok = cu_gyro_step(&state, &config, &sample, frames[run % 4], 1, now, &look);
            CU_CHECK(ok == expected.has_value());
            if (ok && expected) {
                ++produced;
                CU_CHECK(look.yaw_rate == expected->yawRate);
                CU_CHECK(look.pitch_rate == expected->pitchRate);
                CU_CHECK(look.seconds == expected->seconds);
            }
        }
    }
    CU_CHECK(produced > 1000);
}

static void test_stick_and_pointer() {
    for (int i = 0; i < 40000; ++i) {
        const float x = (float)cu_test_random(-1.2, 1.2), y = (float)cu_test_random(-1.2, 1.2);
        const float dead = (float)cu_test_random(.04, .4);
        CU_CHECK(cu_stick_directions(x, y, dead, CU_STICK_DIAGONAL_RATIO) == ref::IOSStickDirections(x, y, dead));
        const bool was = i % 2;
        CU_CHECK(cu_stick_runs(x, y, was, CU_STICK_RUN_ON, CU_STICK_RUN_OFF) == ref::IOSStickRuns(x, y, was));
        float ax, ay;
        cu_stick_radial(x, y, dead, &ax, &ay);
        const ref::Point aim = ref::IOSAnalogLook(x, y, dead);
        CU_CHECK((double)ax == aim.x && (double)ay == aim.y);
        double rx, ry;
        const ref::IOSMouseAxes axes[] = {ref::IOSMouseAxes::Normal, ref::IOSMouseAxes::FoldedPortrait,
                                          ref::IOSMouseAxes::FoldedPortraitUpsideDown};
        cu_mouse_raw_delta(x, y, (cu_mouse_axes)(i % 3), &rx, &ry);
        const ref::Point m = ref::IOSRawMouseDelta(x, y, axes[i % 3]);
        CU_CHECK(rx == m.x && ry == m.y);
    }
    // NOLF2 sampleGamepad look: aim * speed * 700 * elapsed, -aim.y * speed * 520 * elapsed.
    double dx, dy;
    CU_CHECK(cu_stick_look(.8f, -.5f, .16f, 1.3f, CU_STICK_LOOK_RATE_X, CU_STICK_LOOK_RATE_Y, 1. / 60, &dx, &dy));
    const ref::Point aim = ref::IOSAnalogLook(.8f, -.5f, .16f);
    CU_CHECK_NEAR(dx, aim.x * 1.3f * 700 * (1. / 60), 1e-9);
    CU_CHECK_NEAR(dy, -aim.y * 1.3f * 520 * (1. / 60), 1e-9);
    CU_CHECK(!cu_stick_look(.1f, .1f, .16f, 1, 700, 520, .016, &dx, &dy) && dx == 0 && dy == 0);
    CU_CHECK(cu_handheld_mouse_axes(true, true, false, true, false) == CU_MOUSE_AXES_FOLDED_PORTRAIT);
    CU_CHECK(cu_handheld_mouse_axes(true, true, false, true, true) == CU_MOUSE_AXES_FOLDED_PORTRAIT_UPSIDE_DOWN);
    CU_CHECK(cu_handheld_mouse_axes(true, true, true, true, false) == CU_MOUSE_AXES_NORMAL);
    CU_CHECK(cu_handheld_mouse_axes(false, true, false, true, false) == CU_MOUSE_AXES_NORMAL);
    CU_CHECK(cu_stick_axis_directions(-.33f, .33f, CU_STICK_MENU_AXIS_THRESHOLD) == (CU_DIR_LEFT | CU_DIR_UP));
    CU_CHECK(cu_stick_axis_directions(.32f, -.32f, CU_STICK_MENU_AXIS_THRESHOLD) == 0);

    // Pointer buttons: random begin/end/useRaw sequences against the reference.
    for (int run = 0; run < 200; ++run) {
        ref::IOSPointerButtons expected;
        cu_pointer_buttons buttons;
        cu_pointer_buttons_reset(&buttons);
        static const int touches[4] = {0, 1, 2, 3};
        for (int step = 0; step < 50; ++step) {
            const void *touch = &touches[(int)cu_test_random(0, 4)];
            const int op = (int)cu_test_random(0, 3);
            if (op == 0) {
                const unsigned mask = (unsigned)cu_test_random(0, 8);
                CU_CHECK(cu_pointer_buttons_begin(&buttons, touch, mask) == expected.begin(touch, mask));
            } else if (op == 1) {
                CU_CHECK(cu_pointer_buttons_end(&buttons, touch) == expected.end(touch));
            } else {
                const unsigned index = (unsigned)cu_test_random(0, 3);
                cu_pointer_buttons_use_raw(&buttons, index);
                expected.useRaw(index);
            }
            CU_CHECK(buttons.raw_buttons == expected.rawButtons);
        }
    }
}

int main() {
    test_nolf2_gyro_look();
    test_nolf_calibration();
    test_stick_and_pointer();
    return CU_TEST_RESULT("test_references");
}
