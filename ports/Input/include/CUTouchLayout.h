// Touch-control layouts in one format for every port: where each on-screen
// control goes, for each situation the game is in (its context: gameplay,
// menu, cinematic, race...) and each screen shape (posture). Layouts are the
// port's own constant tables. Players do not edit them and nothing is saved.
//
// A control sits in a region: a rectangle the port works out for the current
// screen (region 0 is the whole control area; others are the port's own, such
// as a split panel's toolbar row or one gutter beside the picture). Its centre
// is the region's corner, plus a fraction of the region's size, plus an offset
// in points; its size is in points. Points, not fractions, keep a control
// finger-sized on every device. A layout can let controls grow when the area
// is bigger than the one it was drawn for, up to each control's maximum size.
//
// Pure C, no Apple framework: host-testable and usable from C, C++ and
// Objective-C on any thread (iOS 12-safe).
#ifndef CU_TOUCH_LAYOUT_H
#define CU_TOUCH_LAYOUT_H

#include "CUPortsBase.h"
#include <stdbool.h>

CU_EXTERN_C_BEGIN

// A rectangle in points, origin at the top left (UIKit's axes).
typedef struct {
    double x, y, w, h;
} cu_touch_rect;

typedef enum {
    CU_TOUCH_BUTTON,   // a tap or hold target
    CU_TOUCH_STICK,    // a virtual stick (its rest position and size)
    CU_TOUCH_PAD,      // a look or trackpad surface
    CU_TOUCH_SLIDER,   // a one-axis control (steering slider)
    CU_TOUCH_STRIP     // a row or column of small items (a toolbar, a weapon list)
} cu_touch_kind;

// Screen shapes. A layout lists the ones it serves.
enum {
    CU_TOUCH_LANDSCAPE = 1u << 0,   // handheld landscape: controls over the game picture
    CU_TOUCH_PORTRAIT = 1u << 1,    // handheld portrait
    CU_TOUCH_SIDES = 1u << 2,       // controls in both gutters beside a letterboxed picture
    CU_TOUCH_PANEL = 1u << 3,       // controls on their own panel (Duo tabletop, half of a split screen)
    CU_TOUCH_COVER = 1u << 4,       // the iPhone Duo's cover display
    CU_TOUCH_ANY_POSTURE = 0x1fu
};
typedef unsigned cu_touch_posture;

// Options the shared resolver and checker understand.
enum {
    CU_TOUCH_MAY_OVERHANG = 1u << 0,   // may reach past its region (otherwise moved back inside)
    CU_TOUCH_MAY_OVERLAP = 1u << 1,    // may overlap other controls (a pad under buttons)
    CU_TOUCH_ROUND = 1u << 2           // drawn and hit as a disc: checked by distance, not by its box
};

typedef struct {
    const char *name;       // stable id, unique in its layout ("jump", "fire.left"); a good accessibility id
    int action;             // the port's action for it
    cu_touch_kind kind;
    unsigned region;        // index of the region it sits in; 0 is the control area
    float ax, ay;           // anchor, as fractions of the region's size (0,0 top left; 1,1 bottom right)
    float ox, oy;           // the centre's offset from the anchor, in points (scaled with the layout)
    float w, h;             // size in points at scale 1; h 0 means h = w (a round or square control)
    float max_w, max_h;     // the most it grows to when the layout scales up; 0 keeps w (or h)
    unsigned options;       // CU_TOUCH_MAY_* bits
    unsigned flags;         // the port's own bits (icon variant, shown only with some setting...)
} cu_touch_control;

typedef struct {
    const char *context;            // the situation it is for: "gameplay", "menu", "cinematic", "race"...
    cu_touch_posture postures;      // the screen shapes it serves
    float min_w, min_h;             // the smallest control area (region 0) it fits; 0 for any
    float reference;                // region 0's shorter side at which it is drawn (scale 1); 0 never scales
    float max_scale;                // the most it scales up (1 or less: never)
    const cu_touch_control *controls;
    unsigned count;
} cu_touch_layout;

// The first layout for this context and posture whose minimum size fits the
// area, or NULL. Order the variants from the roomiest to the most compact.
CU_EXPORT const cu_touch_layout *cu_touch_layout_pick(const cu_touch_layout *layouts, unsigned count,
                                                      const char *context, cu_touch_posture posture,
                                                      cu_touch_rect area);

// How much the layout scales in this control area: its shorter side over the
// layout's reference, from 1 up to max_scale (never below 1: a layout is drawn
// for the smallest area it serves).
CU_EXPORT double cu_touch_layout_scale(const cu_touch_layout *layout, cu_touch_rect area);

// One control's frame. A control whose region is missing or empty gets an
// empty frame (hidden).
CU_EXPORT cu_touch_rect cu_touch_control_frame(const cu_touch_control *control, const cu_touch_rect *regions,
                                               unsigned region_count, double scale);

// Every control's frame, in the layout's order, at the layout's scale for
// region 0. `frames` holds layout->count rectangles. Returns the scale used.
CU_EXPORT double cu_touch_layout_frames(const cu_touch_layout *layout, const cu_touch_rect *regions,
                                        unsigned region_count, cu_touch_rect *frames);

// The control with this name, or NULL.
CU_EXPORT const cu_touch_control *cu_touch_layout_find(const cu_touch_layout *layout, const char *name);

CU_EXPORT bool cu_touch_rect_empty(cu_touch_rect r);
CU_EXPORT bool cu_touch_rect_intersects(cu_touch_rect a, cu_touch_rect b);
// Whether the point lies in the rectangle (its top and left edges included).
CU_EXPORT bool cu_touch_rect_contains(cu_touch_rect r, double x, double y);

// ---- Floating sticks ----

// One model for a touch stick's input and its drawing, so what is drawn is
// what it reads. A floating stick rests at its face. A touch that begins
// anywhere the port lets a stick start (its region: a band or half of the
// screen beside the face, the port's own buttons keeping their touches) moves
// the face under that finger until it lifts; then the face goes home and the
// knob springs back to its centre.
//
// 1. On touch-down, cu_touch_float_face gives the face; its centre is the
//    stick's origin for the whole touch, for the input and the drawing alike.
//    Near the region's edge the face is kept inside it, so the origin is
//    pulled in from the finger and the stick reads that offset at once.
//    The origin does not follow a drag past the rim.
// 2. Each move, cu_touch_stick_read turns the finger's offset from the origin
//    into the reading the game gets and the knob's offset from the face's
//    centre. The knob holds still while the reading is in the dead zone, then
//    goes out along the reading's heading; at a full reading its centre is at
//    `travel` (its edge on the rim of the round base) and it stays there past
//    it, pointing at the finger.
//
// Every length is in points, scaled with the layout by the port. A slider is
// a stick with one axis. Screen axes: +x right, +y down (a GameController
// stick reports +y up).

// The face for a touch that began at (x, y): `rest`'s size centred there, then
// moved back inside `area` where it would reach past it (centred on an axis
// the area is too small for). An empty `area` does not bound it; an empty
// `rest` or a point that is not finite gives `rest`.
CU_EXPORT cu_touch_rect cu_touch_float_face(cu_touch_rect rest, cu_touch_rect area, double x, double y);

enum {
    CU_TOUCH_AXIS_X = 1u << 0,
    CU_TOUCH_AXIS_Y = 1u << 1,
    CU_TOUCH_AXES = CU_TOUCH_AXIS_X | CU_TOUCH_AXIS_Y
};

typedef struct {
    double reach;       // the finger's distance from the origin for a full reading
    double dead_zone;   // the distance inside which it reads zero (below reach)
    double travel;      // the knob centre's distance from the face's centre at a full reading
    unsigned axes;      // CU_TOUCH_AXES for a stick; one axis for a slider (the other reads 0)
    // A short push walks and a far one runs: the run starts at run_on and holds down
    // to run_off (hysteresis, below run_on), so it does not flicker at the edge.
    // 0 for a stick that never runs. A port that runs at a full reading sets
    // run_on to reach.
    double run_on, run_off;
} cu_touch_stick;

// The reading for a finger (dx, dy) from the origin: on the stick's axes, its
// length is 0 within the dead zone, rises to 1 at `reach` and stays 1 past it,
// on the finger's heading (cu_stick_radial on (dx, dy) / reach with a dead
// zone of dead_zone / reach). The knob is the reading times `travel`. Returns
// whether the reading is outside the dead zone. A stick with no axes, a reach
// not past its dead zone or a motion that is not finite reads 0. Any output
// pointer may be NULL.
CU_EXPORT bool cu_touch_stick_read(const cu_touch_stick *stick, double dx, double dy, double *value_x,
                                   double *value_y, double *knob_x, double *knob_y);

// Whether the finger (dx, dy) from the origin runs, given whether it ran: on the
// stick's axes, outside the dead zone, at least run_on away (run_off while it
// already runs). A port with a run lock (always run) usually sends this as
// its Run modifier XOR the lock, so the push decides the speed either way.
CU_EXPORT bool cu_touch_stick_runs(const cu_touch_stick *stick, double dx, double dy, bool was_running);

// ---- Placed controls: what every layout produces ----

// A control at its place on the current screen. A table resolves into these
// (cu_touch_layout_place); a port whose layout is fitted to the space by code
// (a grid whose keys shrink to fit) fills them itself, with the same names,
// kinds and options. Overlays draw and hit-test them, and the checker below
// works on them, so every port's layouts are checked the same way.
typedef struct {
    const char *name;       // stable id, unique on the screen
    int action;
    cu_touch_kind kind;
    cu_touch_rect frame;    // empty: hidden
    cu_touch_rect bounds;   // the area it must stay inside (its region)
    unsigned options;       // CU_TOUCH_MAY_* and CU_TOUCH_ROUND
    unsigned flags;         // the port's own bits
} cu_touch_placed;

// Every control of the layout at its place, in table order, at the layout's
// scale for region 0. `placed` holds layout->count entries. Returns the scale.
CU_EXPORT double cu_touch_layout_place(const cu_touch_layout *layout, const cu_touch_rect *regions,
                                       unsigned region_count, cu_touch_placed *placed);

// ---- Checking placed controls (host tests) ----

typedef enum {
    CU_TOUCH_ISSUE_OUTSIDE,     // `a` reaches past its bounds (without CU_TOUCH_MAY_OVERHANG)
    CU_TOUCH_ISSUE_OVERLAP,     // `a` and `b` are closer than the gap (neither may overlap; two
                                // round controls by distance, others by their boxes)
    CU_TOUCH_ISSUE_SMALL,       // `a` is smaller than the minimum target in either direction
    CU_TOUCH_ISSUE_KEEP_OUT,    // `a` touches keep-out rectangle number `b`
    CU_TOUCH_ISSUE_NAME         // `a` has no name, or the same name as `b`
} cu_touch_issue_kind;

typedef struct {
    cu_touch_issue_kind kind;
    unsigned a, b;              // control indexes (b: the other control, or the keep-out rectangle)
} cu_touch_issue;

// Checks placed controls: each inside its bounds with a finite frame, at
// least `min_target` points each way (44 is Apple's minimum), `gap` points
// clear of the others, not over the keep-out rectangles (a HUD counter, a
// camera; CU_TOUCH_MAY_OVERLAP does not exempt a control from them), and
// named once. Hidden controls are skipped (names still count). Writes up to
// `capacity` issues and returns how many there are in all.
CU_EXPORT unsigned cu_touch_check(const cu_touch_placed *controls, unsigned count, double min_target, double gap,
                                  const cu_touch_rect *keep_out, unsigned keep_out_count, cu_touch_issue *issues,
                                  unsigned capacity);

// The same for a table in these regions (cu_touch_layout_place, then cu_touch_check).
CU_EXPORT unsigned cu_touch_layout_check(const cu_touch_layout *layout, const cu_touch_rect *regions,
                                         unsigned region_count, double min_target, double gap,
                                         const cu_touch_rect *keep_out, unsigned keep_out_count,
                                         cu_touch_issue *issues, unsigned capacity);

// Describes an issue in English ("jump overlaps crouch"), for test output.
// `context` prefixes it ("gameplay: ..."); NULL for none.
CU_EXPORT void cu_touch_issue_describe(const cu_touch_placed *controls, unsigned count, const char *context,
                                       cu_touch_issue issue, char *out, unsigned capacity);

// ---- Reference screens (host tests) ----

// A screen every port checks its layouts on: its size in points and safe-area
// insets in one orientation, with the posture a port would usually use there.
typedef struct {
    const char *name;
    double w, h;
    double top, left, bottom, right;
    cu_touch_posture posture;
} cu_touch_screen;

// In landscape: iPhone SE, iPhone 16, iPhone 16 Pro Max, iPad mini, 11- and
// 13-inch iPads; in portrait: the three iPhones and the iPad mini; the iPhone
// Duo's cover and open displays, and the lower half of its open display in
// portrait (tabletop panel).
CU_EXPORT const cu_touch_screen *cu_touch_screens(unsigned *count);

// The screen's safe area as a rectangle.
CU_EXPORT cu_touch_rect cu_touch_screen_safe_area(const cu_touch_screen *screen);

CU_EXTERN_C_END

#endif
