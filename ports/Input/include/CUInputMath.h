// Pure C input math shared by the port input modules: stick shaping, digital
// stick directions, pointer-button bookkeeping for UIKit indirect pointer
// touches, and GCMouse axis correction for folded displays.
// No Apple framework is needed; host tests build it on macOS.
// Source: src/cu_input_math.c.
#ifndef CU_INPUT_MATH_H
#define CU_INPUT_MATH_H

#include "CUInputBase.h"

CU_EXTERN_C_BEGIN
CU_INPUT_ASSUME_NONNULL_BEGIN

// Digital direction bits. GameController sticks report +y toward forward/up,
// unlike UIKit touches.
enum {
    CU_DIR_LEFT = 1u << 0,
    CU_DIR_RIGHT = 1u << 1,
    CU_DIR_UP = 1u << 2,
    CU_DIR_DOWN = 1u << 3
};

// Defaults (NOLF2): a heading needs at least 38% of the stick length on an
// axis, so shallow diagonals stay cardinal. Run hysteresis .65 on, .55 off.
#define CU_STICK_DIAGONAL_RATIO 0.38f
#define CU_STICK_RUN_ON 0.65f
#define CU_STICK_RUN_OFF 0.55f
// Menu-style per-axis threshold NOLF2 uses for stick-to-dpad outside gameplay.
#define CU_STICK_MENU_AXIS_THRESHOLD 0.32f
// Right-stick look rates in counts per second at full deflection (NOLF2).
#define CU_STICK_LOOK_RATE_X 700.0f
#define CU_STICK_LOOK_RATE_Y 520.0f

CU_EXPORT float cu_clampf(float value, float minimum, float maximum);

// Eight digital headings from an analog stick. Length <= dead_zone gives 0.
CU_EXPORT unsigned cu_stick_directions(float x, float y, float dead_zone, float diagonal_ratio);

// Per-axis thresholds (strict), e.g. CU_STICK_MENU_AXIS_THRESHOLD.
CU_EXPORT unsigned cu_stick_axis_directions(float x, float y, float threshold);

// Run state with hysteresis: on at >= on_length, off below off_length.
CU_EXPORT bool cu_stick_runs(float x, float y, bool was_running, float on_length, float off_length);

// Radial dead zone: applied to the vector length so shallow diagonals keep
// both axes; the remaining range is rescaled to 0..1. Returns false (and
// zeros) inside the dead zone.
CU_EXPORT bool cu_stick_radial(float x, float y, float dead_zone, float *out_x, float *out_y);

// Right-stick look delta for one frame, in engine look counts with screen
// axes (+x right, +y down): radial dead zone, then speed * rate * elapsed.
// Returns false when the stick rests in its dead zone.
CU_EXPORT bool cu_stick_look(float x, float y, float dead_zone, float speed, float rate_x, float rate_y,
                             double elapsed, double *out_dx, double *out_dy);

// UIKit identifies a click by its touch sequence. Its terminal button mask
// describes the click and must never generate a new press. A device may also
// deliver some buttons via GCMouse; once a button delivers raw edges, use the
// raw stream for that button in the current input context.
#define CU_POINTER_BUTTON_COUNT 3u // Primary, secondary, middle.
typedef struct cu_pointer_buttons {
    const void *CU_INPUT_NULLABLE contact[CU_POINTER_BUTTON_COUNT];
    unsigned raw_buttons;
} cu_pointer_buttons;

CU_EXPORT void cu_pointer_buttons_reset(cu_pointer_buttons *buttons);
// Returns the mask of buttons newly pressed by this touch.
CU_EXPORT unsigned cu_pointer_buttons_begin(cu_pointer_buttons *buttons, const void *touch, unsigned mask);
// Returns the mask of buttons this touch released.
CU_EXPORT unsigned cu_pointer_buttons_end(cu_pointer_buttons *buttons, const void *touch);
CU_EXPORT void cu_pointer_buttons_use_raw(cu_pointer_buttons *buttons, unsigned index);

// GCMouse reports +y upward. On a foldable's folded portrait display with an
// external screen, raw axes are a quarter turn from the handheld view. UIKit
// hover is already in view coordinates and never goes through this path.
typedef enum cu_mouse_axes {
    CU_MOUSE_AXES_NORMAL = 0,
    CU_MOUSE_AXES_FOLDED_PORTRAIT = 1,
    CU_MOUSE_AXES_FOLDED_PORTRAIT_UPSIDE_DOWN = 2
} cu_mouse_axes;

CU_EXPORT cu_mouse_axes cu_handheld_mouse_axes(bool foldable, bool split, bool division_empty, bool portrait,
                                               bool upside_down);
// Raw GCMouse delta to screen axes (+x right, +y down).
CU_EXPORT void cu_mouse_raw_delta(double x, double y, cu_mouse_axes axes, double *out_x, double *out_y);

CU_INPUT_ASSUME_NONNULL_END
CU_EXTERN_C_END

#endif
