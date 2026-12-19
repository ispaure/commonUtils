// Pure C input math. See include/CUInputMath.h.
#include "CUInputMath.h"

#include <math.h>
#include <string.h>

float cu_clampf(float value, float minimum, float maximum) {
    return value < minimum ? minimum : (value > maximum ? maximum : value);
}

unsigned cu_stick_directions(float x, float y, float dead_zone, float diagonal_ratio) {
    const float length = hypotf(x, y);
    if (!(length > dead_zone)) return 0;
    const float threshold = length * diagonal_ratio;
    return (x < -threshold ? CU_DIR_LEFT : x > threshold ? CU_DIR_RIGHT : 0u) |
           (y > threshold ? CU_DIR_UP : y < -threshold ? CU_DIR_DOWN : 0u);
}

unsigned cu_stick_axis_directions(float x, float y, float threshold) {
    return (x < -threshold ? CU_DIR_LEFT : x > threshold ? CU_DIR_RIGHT : 0u) |
           (y > threshold ? CU_DIR_UP : y < -threshold ? CU_DIR_DOWN : 0u);
}

bool cu_stick_runs(float x, float y, bool was_running, float on_length, float off_length) {
    return hypotf(x, y) >= (was_running ? off_length : on_length);
}

bool cu_stick_radial(float x, float y, float dead_zone, float *out_x, float *out_y) {
    const float length = hypotf(x, y);
    float rx = 0, ry = 0;
    if (length > dead_zone && dead_zone < 1) {
        const float scale = (fminf(1.f, length) - dead_zone) / ((1 - dead_zone) * length);
        rx = x * scale;
        ry = y * scale;
    }
    if (out_x) *out_x = rx;
    if (out_y) *out_y = ry;
    return rx != 0 || ry != 0;
}

bool cu_stick_look(float x, float y, float dead_zone, float speed, float rate_x, float rate_y,
                   double elapsed, double *out_dx, double *out_dy) {
    float ax = 0, ay = 0;
    const bool moved = cu_stick_radial(x, y, dead_zone, &ax, &ay);
    if (out_dx) *out_dx = moved ? (double)ax * speed * rate_x * elapsed : 0;
    if (out_dy) *out_dy = moved ? -(double)ay * speed * rate_y * elapsed : 0;
    return moved;
}

void cu_pointer_buttons_reset(cu_pointer_buttons *buttons) {
    if (buttons) memset(buttons, 0, sizeof *buttons);
}

unsigned cu_pointer_buttons_begin(cu_pointer_buttons *buttons, const void *touch, unsigned mask) {
    unsigned pressed = 0;
    for (unsigned i = 0; i < CU_POINTER_BUTTON_COUNT; ++i) {
        const unsigned bit = 1u << i;
        if ((mask & bit) && !(buttons->raw_buttons & bit) && !buttons->contact[i]) {
            buttons->contact[i] = touch;
            pressed |= bit;
        }
    }
    return pressed;
}

unsigned cu_pointer_buttons_end(cu_pointer_buttons *buttons, const void *touch) {
    unsigned released = 0;
    for (unsigned i = 0; i < CU_POINTER_BUTTON_COUNT; ++i) {
        if (buttons->contact[i] == touch) {
            buttons->contact[i] = NULL;
            released |= 1u << i;
        }
    }
    return released;
}

void cu_pointer_buttons_use_raw(cu_pointer_buttons *buttons, unsigned index) {
    if (index >= CU_POINTER_BUTTON_COUNT) return;
    buttons->raw_buttons |= 1u << index;
    buttons->contact[index] = NULL;
}

cu_mouse_axes cu_handheld_mouse_axes(bool foldable, bool split, bool division_empty, bool portrait,
                                     bool upside_down) {
    if (!foldable || !split || division_empty || !portrait) return CU_MOUSE_AXES_NORMAL;
    return upside_down ? CU_MOUSE_AXES_FOLDED_PORTRAIT_UPSIDE_DOWN : CU_MOUSE_AXES_FOLDED_PORTRAIT;
}

void cu_mouse_raw_delta(double x, double y, cu_mouse_axes axes, double *out_x, double *out_y) {
    double rx, ry;
    switch (axes) {
        case CU_MOUSE_AXES_FOLDED_PORTRAIT: rx = -y; ry = -x; break;
        case CU_MOUSE_AXES_FOLDED_PORTRAIT_UPSIDE_DOWN: rx = y; ry = x; break;
        case CU_MOUSE_AXES_NORMAL:
        default: rx = x; ry = -y; break;
    }
    if (out_x) *out_x = rx;
    if (out_y) *out_y = ry;
}
