// Pure C gyro look core. See include/CUGyroLook.h.
#include "CUGyroLook.h"

#include <math.h>
#include <string.h>

void cu_gyro_config_default(cu_gyro_config *config) {
    memset(config, 0, sizeof *config);
    config->counts_per_radian = 180;
    config->max_sensitivity = 4;
    config->deadband = .012;
    config->soft_threshold = 0;
    config->max_gap = .1;
    config->max_sample_age = 0;
    config->max_rate = 0;
    config->yaw_mode = CU_GYRO_YAW_LOCAL;
    config->min_gravity = .3;
    config->world_blend_none = .5;
    config->world_blend_full = .8;
    config->stationary_limit = .1;
    config->stationary_stability = .035;
    config->calibration_time = .25;
    config->calibration_samples = 8;
}

void cu_gyro_config_world(cu_gyro_config *config) {
    cu_gyro_config_default(config);
    config->counts_per_radian = 1.5 * 57.29578 / 0.066;
    config->deadband = 0;
    config->soft_threshold = .05;
    config->yaw_mode = CU_GYRO_YAW_WORLD;
}

void cu_gyro_config_calibrated(cu_gyro_config *config) {
    cu_gyro_config_default(config);
    config->deadband = 0;
    config->max_sample_age = .1;
    config->max_rate = 100;
    config->calibrate_bias = true;
}

cu_gyro_frame cu_gyro_frame_for_interface_orientation(long orientation) {
    switch (orientation) {
        case 1: return CU_GYRO_FRAME_VIEW;
        case 2: return CU_GYRO_FRAME_UPSIDE_DOWN;
        case 3: return CU_GYRO_FRAME_LANDSCAPE_RIGHT;
        case 4: return CU_GYRO_FRAME_LANDSCAPE_LEFT;
        default: return CU_GYRO_FRAME_UNKNOWN;
    }
}

static double dot3(const double a[3], const double b[3]) {
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
}

static bool finite3(const double v[3]) {
    return isfinite(v[0]) && isfinite(v[1]) && isfinite(v[2]);
}

// The screen's right and up axes in the sample frame.
static bool frame_axes(cu_gyro_frame frame, double right[3], double up[3]) {
    memset(right, 0, 3 * sizeof *right);
    memset(up, 0, 3 * sizeof *up);
    switch (frame) {
        case CU_GYRO_FRAME_VIEW: right[0] = 1; up[1] = 1; return true;
        case CU_GYRO_FRAME_UPSIDE_DOWN: right[0] = -1; up[1] = -1; return true;
        case CU_GYRO_FRAME_LANDSCAPE_LEFT: right[1] = 1; up[0] = -1; return true;
        case CU_GYRO_FRAME_LANDSCAPE_RIGHT: right[1] = -1; up[0] = 1; return true;
        case CU_GYRO_FRAME_UNKNOWN:
        default: return false;
    }
}

static double filtered(double rate, const cu_gyro_config *config) {
    if (config->deadband > 0) rate = copysign(fmax(0., fabs(rate) - config->deadband), rate);
    if (config->soft_threshold > 0) {
        const double magnitude = fabs(rate);
        if (magnitude < config->soft_threshold) rate *= magnitude / config->soft_threshold;
    }
    return rate;
}

bool cu_gyro_look_rates(const cu_gyro_config *config, const double *rate, const double *gravity,
                        cu_gyro_frame frame, double elapsed, double sensitivity, cu_gyro_look *out) {
    cu_gyro_look look = {0, 0, 0, 0, 0};
    if (out) *out = look;
    double right[3], up[3];
    if (!config || !rate || !frame_axes(frame, right, up)) return false;
    if (!(elapsed > 0 && elapsed <= config->max_gap && sensitivity > 0) || !isfinite(elapsed) ||
        !isfinite(sensitivity) || !finite3(rate))
        return false;
    const bool world = config->yaw_mode == CU_GYRO_YAW_WORLD;
    if (world && (!gravity || !finite3(gravity))) return false;

    double w[3] = {rate[0], rate[1], rate[2]};
    double g[3] = {0, 0, 0};
    if (gravity) memcpy(g, gravity, sizeof g);
    if (config->quarter_turn) {
        double x = w[0]; w[0] = -w[1]; w[1] = x;
        x = g[0]; g[0] = -g[1]; g[1] = x;
    }

    // Counter-clockwise conventions: pitch > 0 tilts the top of the screen
    // toward the player; yaw > 0 turns left.
    const double pitch = dot3(w, right);
    double yaw = dot3(w, up);
    if (world) {
        const double norm = sqrt(dot3(g, g));
        if (!(norm > config->min_gravity)) return false;
        const double vertical[3] = {-g[0] / norm, -g[1] / norm, -g[2] / norm};
        // Lying on its side, the real vertical runs along the screen's
        // horizontal axis: world yaw would double the pitch. Blend back to
        // the screen's up axis as the vertical's share off that axis falls.
        const double along = dot3(vertical, right);
        const double across = sqrt(fmax(0, 1 - along * along));
        const double span = config->world_blend_full - config->world_blend_none;
        double k = span > 0 ? (across - config->world_blend_none) / span : (across >= config->world_blend_full);
        k = fmin(1, fmax(0, k));
        k = k * k * (3 - 2 * k);
        yaw = k * dot3(w, vertical) + (1 - k) * yaw;
    }

    double yaw_rate = -filtered(yaw, config);
    double pitch_rate = -filtered(pitch, config);
    if (config->invert_x) yaw_rate = -yaw_rate;
    if (config->invert_y) pitch_rate = -pitch_rate;
    const double scale = elapsed * config->counts_per_radian * fmin(config->max_sensitivity, sensitivity);
    look.dx = scale * yaw_rate;
    look.dy = scale * pitch_rate;
    look.yaw_rate = (float)yaw_rate;
    look.pitch_rate = (float)pitch_rate;
    look.seconds = (float)elapsed;
    if (out) *out = look;
    return true;
}

void cu_gyro_reset(cu_gyro_state *state, double now) {
    memset(state, 0, sizeof *state);
    if (now > 0) {
        state->previous_time = now;
        state->has_previous = true;
    }
}

void cu_gyro_reset_timing(cu_gyro_state *state) {
    state->previous_time = 0;
    state->has_previous = false;
}

bool cu_gyro_is_calibrated(const cu_gyro_state *state) {
    return state && state->has_bias;
}

static void calibrate(cu_gyro_state *state, const cu_gyro_config *config, const double rate[3], double timestamp) {
    if (sqrt(dot3(rate, rate)) > config->stationary_limit) {
        state->stationary_count = 0;
        return;
    }
    const double drift[3] = {rate[0] - state->reference[0], rate[1] - state->reference[1],
                             rate[2] - state->reference[2]};
    if (!state->stationary_count || sqrt(dot3(drift, drift)) > config->stationary_stability) {
        state->stationary_since = timestamp;
        state->stationary_count = 0;
        memcpy(state->reference, rate, sizeof state->reference);
        memset(state->total, 0, sizeof state->total);
    }
    for (int i = 0; i < 3; ++i) state->total[i] += rate[i];
    ++state->stationary_count;
    if (state->stationary_count >= config->calibration_samples &&
        timestamp - state->stationary_since >= config->calibration_time) {
        for (int i = 0; i < 3; ++i) state->bias[i] = state->total[i] / state->stationary_count;
        state->has_bias = true;
    }
}

bool cu_gyro_step(cu_gyro_state *state, const cu_gyro_config *config, const cu_gyro_sample *sample,
                  cu_gyro_frame frame, double sensitivity, double now, cu_gyro_look *out) {
    if (out) memset(out, 0, sizeof *out);
    if (!state || !config || !sample || !isfinite(sample->timestamp) || !finite3(sample->rate)) return false;
    if (config->calibrate_bias && frame == CU_GYRO_FRAME_UNKNOWN) return false;
    if (config->max_sample_age > 0 && now > 0 &&
        (sample->timestamp > now || now - sample->timestamp > config->max_sample_age))
        return false;
    if (config->max_rate > 0 && !(sqrt(dot3(sample->rate, sample->rate)) <= config->max_rate)) return false;
    if (state->has_previous && sample->timestamp <= state->previous_time) return false;

    const double elapsed = state->has_previous ? sample->timestamp - state->previous_time : 0;
    state->previous_time = sample->timestamp;
    state->has_previous = true;

    double rate[3] = {sample->rate[0], sample->rate[1], sample->rate[2]};
    if (config->calibrate_bias) {
        if (elapsed > config->max_gap) {
            state->has_bias = false;
            state->stationary_count = 0;
        }
        if (!state->has_bias) {
            calibrate(state, config, rate, sample->timestamp);
            return false;
        }
        for (int i = 0; i < 3; ++i) rate[i] -= state->bias[i];
    }
    return cu_gyro_look_rates(config, rate, sample->has_gravity ? sample->gravity : NULL, frame, elapsed,
                              sensitivity, out);
}
