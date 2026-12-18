// Host tests for the pure C gyro core (src/cu_gyro.c): Portal 2 world-yaw
// equivalence (reference copied from portal2-ios runtime/ios/gyro_aim.c and
// its checks), rejections, filters and the stateful clock.
#include "CUGyroLook.h"
#include "cu_test.h"

#include <string.h>

// ---- Reference: portal2-ios rt_gyro_delta (orient +1 landscape left,
// -1 landscape right, 2 portrait), copied verbatim apart from names. ----
#define REF_PORTRAIT 2
typedef struct { double counts_per_rad, tighten; int turn; } ref_params;
static double ref_tightened(double rate, double threshold) {
    double a = fabs(rate);
    return a < threshold ? rate * (a / threshold) : rate;
}
static int ref_delta(const ref_params *p, const double w[3], const double g[3], int orient, double dt, double out[2]) {
    out[0] = out[1] = 0;
    if (!orient || !(dt > 0) || dt > 0.1) return 0;
    double norm = sqrt(g[0] * g[0] + g[1] * g[1] + g[2] * g[2]);
    if (!(norm > 0.3)) return 0;
    double wv[3] = {w[0], w[1], w[2]}, gv[3] = {g[0], g[1], g[2]};
    if (p->turn) {
        double x = wv[0]; wv[0] = -wv[1]; wv[1] = x;
        x = gv[0]; gv[0] = -gv[1]; gv[1] = x;
    }
    double up[3] = {-gv[0] / norm, -gv[1] / norm, -gv[2] / norm};
    double pitch = orient == REF_PORTRAIT ? wv[0] : orient * wv[1];
    double along = orient == REF_PORTRAIT ? up[0] : orient * up[1];
    double across = sqrt(fmax(0, 1 - along * along));
    double k = fmin(1, fmax(0, (across - 0.5) / 0.3));
    k = k * k * (3 - 2 * k);
    double local = orient == REF_PORTRAIT ? wv[1] : -orient * wv[0];
    double yaw = k * (wv[0] * up[0] + wv[1] * up[1] + wv[2] * up[2]) + (1 - k) * local;
    yaw = ref_tightened(yaw, p->tighten);
    pitch = ref_tightened(pitch, p->tighten);
    out[0] = -yaw * dt * p->counts_per_rad;
    out[1] = -pitch * dt * p->counts_per_rad;
    return out[0] != 0 || out[1] != 0;
}

static cu_gyro_frame frame_for_orient(int orient) {
    return orient == REF_PORTRAIT ? CU_GYRO_FRAME_VIEW
         : orient == 1 ? CU_GYRO_FRAME_LANDSCAPE_LEFT
         : orient == -1 ? CU_GYRO_FRAME_LANDSCAPE_RIGHT : CU_GYRO_FRAME_UNKNOWN;
}

static void world_config(cu_gyro_config *c, double counts, double tighten, int turn) {
    cu_gyro_config_world(c);
    c->counts_per_radian = counts;
    c->soft_threshold = tighten;
    c->quarter_turn = turn != 0;
}

static void test_world_matches_portal2(void) {
    const int orients[] = {1, -1, REF_PORTRAIT, 0};
    for (int i = 0; i < 20000; ++i) {
        const ref_params p = {cu_test_random(10, 3000), i % 3 ? 0.05 : 0, i % 2};
        const int orient = orients[i % 4];
        double w[3], g[3], out[2];
        for (int j = 0; j < 3; ++j) {
            w[j] = cu_test_random(-4, 4);
            g[j] = cu_test_random(-1, 1);
        }
        if (i % 7 == 0) w[0] = cu_test_random(-.06, .06); // Inside the soft band.
        const double dt = i % 11 == 0 ? cu_test_random(.09, .12) : cu_test_random(0, .02);
        const int ref = ref_delta(&p, w, g, orient, dt, out);
        cu_gyro_config c;
        world_config(&c, p.counts_per_rad, p.tighten, p.turn);
        cu_gyro_look look;
        const bool ok = cu_gyro_look_rates(&c, w, g, frame_for_orient(orient), dt, 1, &look);
        if (ref) CU_CHECK(ok);
        if (!ok) CU_CHECK(!ref);
        CU_CHECK_NEAR(look.dx, out[0], 1e-9 * (1 + fabs(out[0])));
        CU_CHECK_NEAR(look.dy, out[1], 1e-9 * (1 + fabs(out[1])));
    }
}

// Portal 2's own checks (tests/checks_gyro_aim.c), through the new API.
static void turn(int orient, const double g[3], const double w[3], double out[2], int quarter) {
    cu_gyro_config c;
    world_config(&c, 1000, 0.05, quarter);
    cu_gyro_look look;
    CU_CHECK(cu_gyro_look_rates(&c, w, g, frame_for_orient(orient), 0.01, 1, &look));
    out[0] = look.dx;
    out[1] = look.dy;
}

static void test_portal2_checks(void) {
    double out[2];
    const double left_g[3] = {1, 0, 0};
    turn(1, left_g, (double[3]){-1, 0, 0}, out, 0);
    CU_CHECK(out[0] < 0 && fabs(out[1]) < 1e-9);
    CU_CHECK_NEAR(out[0], -10, 1e-9);
    turn(1, left_g, (double[3]){0, 1, 0}, out, 0);
    CU_CHECK(out[1] < 0 && fabs(out[0]) < 1e-9);
    const double right_g[3] = {-1, 0, 0};
    turn(-1, right_g, (double[3]){1, 0, 0}, out, 0);
    CU_CHECK(out[0] < 0);
    turn(-1, right_g, (double[3]){0, -1, 0}, out, 0);
    CU_CHECK(out[1] < 0);
    turn(-1, right_g, (double[3]){0, 1, 0}, out, 0);
    CU_CHECK(out[1] > 0);
    const double up_g[3] = {0, -1, 0};
    turn(REF_PORTRAIT, up_g, (double[3]){0, 1, 0}, out, 0);
    CU_CHECK(out[0] < 0 && fabs(out[1]) < 1e-9 && fabs(out[0] + 10) < 1e-9);
    turn(REF_PORTRAIT, up_g, (double[3]){1, 0, 0}, out, 0);
    CU_CHECK(out[1] < 0 && fabs(out[0]) < 1e-9 && fabs(out[1] + 10) < 1e-9);
    const double s = sqrt(0.5);
    turn(REF_PORTRAIT, (double[3]){0, -s, -s}, (double[3]){0, s, s}, out, 0);
    CU_CHECK(fabs(out[0] + 10) < 1e-9 && fabs(out[1]) < 1e-9);
    // Wide display (quarter turn).
    for (int orient = -1; orient <= 1; orient += 2) {
        const double g[3] = {0, -0.71 * orient, -0.7};
        turn(orient, g, (double[3]){orient, 0, 0}, out, 1);
        CU_CHECK(fabs(out[1] + 10) < 1e-9 && fabs(out[0]) < 1e-9);
        turn(orient, g, (double[3]){0, 0.71 * orient, 0.7}, out, 1);
        CU_CHECK(out[0] < -9 && fabs(out[1]) < 1e-9);
    }
    // Soft band: unchanged at the threshold, a quarter at half, gaps rejected.
    cu_gyro_config c;
    world_config(&c, 1000, 0.05, 0);
    cu_gyro_look look;
    const double g[3] = {1, 0, 0};
    CU_CHECK(!cu_gyro_look_rates(&c, (double[3]){-0.05, 0, 0}, g, CU_GYRO_FRAME_LANDSCAPE_LEFT, 1, 1, &look));
    CU_CHECK(cu_gyro_look_rates(&c, (double[3]){-0.05, 0, 0}, g, CU_GYRO_FRAME_LANDSCAPE_LEFT, 0.1, 1, &look));
    CU_CHECK_NEAR(look.dx, -0.05 * 0.1 * 1000, 1e-9);
    CU_CHECK(cu_gyro_look_rates(&c, (double[3]){-0.025, 0, 0}, g, CU_GYRO_FRAME_LANDSCAPE_LEFT, 0.1, 1, &look));
    CU_CHECK_NEAR(look.dx, -0.025 * 0.5 * 0.1 * 1000, 1e-9);
    CU_CHECK(!cu_gyro_look_rates(&c, (double[3]){-1, 0, 0}, g, CU_GYRO_FRAME_UNKNOWN, 0.01, 1, &look));
    CU_CHECK(!cu_gyro_look_rates(&c, (double[3]){-1, 0, 0}, (double[3]){0, 0, 0}, CU_GYRO_FRAME_LANDSCAPE_LEFT,
                                 0.01, 1, &look));
    CU_CHECK(!cu_gyro_look_rates(&c, (double[3]){-1, 0, 0}, NULL, CU_GYRO_FRAME_LANDSCAPE_LEFT, 0.01, 1, &look));
    CU_CHECK(!cu_gyro_look_rates(&c, (double[3]){-1, 0, 0}, g, CU_GYRO_FRAME_LANDSCAPE_LEFT, 0, 1, &look));
}

static void test_local_defaults(void) {
    cu_gyro_config c;
    cu_gyro_config_default(&c);
    CU_CHECK(c.counts_per_radian == 180 && c.max_sensitivity == 4 && c.deadband == .012 && c.max_gap == .1);
    CU_CHECK(c.yaw_mode == CU_GYRO_YAW_LOCAL && !c.calibrate_bias && c.soft_threshold == 0);
    cu_gyro_look look;
    // Portrait, top of the screen toward the player (+x): look up (dy < 0).
    CU_CHECK(cu_gyro_look_rates(&c, (double[3]){1, 0, 0}, NULL, CU_GYRO_FRAME_VIEW, .01, 1, &look));
    CU_CHECK_NEAR(look.dy, -(1 - .012) * .01 * 180, 1e-12);
    CU_CHECK(look.dx == 0);
    // Turning left (+y in portrait) looks left.
    CU_CHECK(cu_gyro_look_rates(&c, (double[3]){0, 1, 0}, NULL, CU_GYRO_FRAME_VIEW, .01, 1, &look));
    CU_CHECK(look.dx < 0);
    // Dead band swallows small rates but the sample is still valid.
    CU_CHECK(cu_gyro_look_rates(&c, (double[3]){.01, -.011, 0}, NULL, CU_GYRO_FRAME_VIEW, .01, 1, &look));
    CU_CHECK(look.dx == 0 && look.dy == 0);
    // Sensitivity clamps at 4; zero, negative, NaN rejected.
    cu_gyro_look four;
    CU_CHECK(cu_gyro_look_rates(&c, (double[3]){1, 0, 0}, NULL, CU_GYRO_FRAME_VIEW, .01, 4, &four));
    CU_CHECK(cu_gyro_look_rates(&c, (double[3]){1, 0, 0}, NULL, CU_GYRO_FRAME_VIEW, .01, 9, &look));
    CU_CHECK(look.dy == four.dy);
    CU_CHECK(!cu_gyro_look_rates(&c, (double[3]){1, 0, 0}, NULL, CU_GYRO_FRAME_VIEW, .01, 0, &look));
    CU_CHECK(!cu_gyro_look_rates(&c, (double[3]){1, 0, 0}, NULL, CU_GYRO_FRAME_VIEW, .01, NAN, &look));
    CU_CHECK(!cu_gyro_look_rates(&c, (double[3]){NAN, 0, 0}, NULL, CU_GYRO_FRAME_VIEW, .01, 1, &look));
    CU_CHECK(!cu_gyro_look_rates(&c, (double[3]){1, 0, 0}, NULL, CU_GYRO_FRAME_VIEW, .1000001, 1, &look));
    CU_CHECK(cu_gyro_look_rates(&c, (double[3]){1, 0, 0}, NULL, CU_GYRO_FRAME_VIEW, .1, 1, &look));
    // Invert flips.
    c.invert_y = true;
    CU_CHECK(cu_gyro_look_rates(&c, (double[3]){1, 0, 0}, NULL, CU_GYRO_FRAME_VIEW, .01, 1, &look));
    CU_CHECK(look.dy > 0);
    // Interface orientation raw values.
    CU_CHECK(cu_gyro_frame_for_interface_orientation(1) == CU_GYRO_FRAME_VIEW);
    CU_CHECK(cu_gyro_frame_for_interface_orientation(2) == CU_GYRO_FRAME_UPSIDE_DOWN);
    CU_CHECK(cu_gyro_frame_for_interface_orientation(3) == CU_GYRO_FRAME_LANDSCAPE_RIGHT);
    CU_CHECK(cu_gyro_frame_for_interface_orientation(4) == CU_GYRO_FRAME_LANDSCAPE_LEFT);
    CU_CHECK(cu_gyro_frame_for_interface_orientation(0) == CU_GYRO_FRAME_UNKNOWN);
}

static void test_stateful_clock(void) {
    cu_gyro_config c;
    cu_gyro_config_default(&c);
    cu_gyro_state s;
    cu_gyro_reset(&s, 0);
    cu_gyro_look look;
    cu_gyro_sample sample = {{1, 0, 0}, {0, 0, 0}, false, 10};
    CU_CHECK(!cu_gyro_step(&s, &c, &sample, CU_GYRO_FRAME_VIEW, 1, 0, &look)); // Seeds the clock.
    CU_CHECK(!cu_gyro_step(&s, &c, &sample, CU_GYRO_FRAME_VIEW, 1, 0, &look)); // Same timestamp.
    sample.timestamp = 10.016;
    CU_CHECK(cu_gyro_step(&s, &c, &sample, CU_GYRO_FRAME_VIEW, 1, 0, &look));
    CU_CHECK_NEAR(look.seconds, .016, 1e-6);
    sample.timestamp = 10.5; // Gap: rejected, but the clock moves on.
    CU_CHECK(!cu_gyro_step(&s, &c, &sample, CU_GYRO_FRAME_VIEW, 1, 0, &look));
    sample.timestamp = 10.51;
    CU_CHECK(cu_gyro_step(&s, &c, &sample, CU_GYRO_FRAME_VIEW, 1, 0, &look));
    cu_gyro_reset_timing(&s);
    sample.timestamp = 10.52;
    CU_CHECK(!cu_gyro_step(&s, &c, &sample, CU_GYRO_FRAME_VIEW, 1, 0, &look));
    // Handoff reset: samples at or before `now` are rejected.
    cu_gyro_reset(&s, 20);
    sample.timestamp = 19.99;
    CU_CHECK(!cu_gyro_step(&s, &c, &sample, CU_GYRO_FRAME_VIEW, 1, 0, &look));
    sample.timestamp = 20.01;
    CU_CHECK(cu_gyro_step(&s, &c, &sample, CU_GYRO_FRAME_VIEW, 1, 0, &look));
}

int main(void) {
    test_world_matches_portal2();
    test_portal2_checks();
    test_local_defaults();
    test_stateful_clock();
    return CU_TEST_RESULT("test_gyro");
}
