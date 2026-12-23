// Touch-control layouts in one format for every port (see CUTouchLayout.h).
#include "CUTouchLayout.h"

#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

bool cu_touch_rect_empty(cu_touch_rect r) { return !(r.w > 0) || !(r.h > 0); }

bool cu_touch_rect_intersects(cu_touch_rect a, cu_touch_rect b) {
    if (cu_touch_rect_empty(a) || cu_touch_rect_empty(b)) return false;
    return a.x < b.x + b.w && b.x < a.x + a.w && a.y < b.y + b.h && b.y < a.y + a.h;
}

bool cu_touch_rect_contains(cu_touch_rect r, double x, double y) {
    return !cu_touch_rect_empty(r) && x >= r.x && y >= r.y && x < r.x + r.w && y < r.y + r.h;
}

// One axis of a floating face: its centre kept `half` inside [start, start + size].
static double float_axis(double centre, double half, double start, double size) {
    if (2 * half >= size) return start + size / 2;
    return fmin(fmax(centre, start + half), start + size - half);
}

cu_touch_rect cu_touch_float_face(cu_touch_rect rest, cu_touch_rect area, double x, double y) {
    if (cu_touch_rect_empty(rest) || !isfinite(rest.x) || !isfinite(rest.y) || !isfinite(x) || !isfinite(y))
        return rest;
    const double half_w = rest.w / 2, half_h = rest.h / 2;
    if (!cu_touch_rect_empty(area) && isfinite(area.x) && isfinite(area.y) && isfinite(area.w) && isfinite(area.h)) {
        x = float_axis(x, half_w, area.x, area.w);
        y = float_axis(y, half_h, area.y, area.h);
    }
    return (cu_touch_rect){x - half_w, y - half_h, rest.w, rest.h};
}

bool cu_touch_stick_read(const cu_touch_stick *stick, double dx, double dy, double *value_x, double *value_y,
                         double *knob_x, double *knob_y) {
    double vx = 0, vy = 0, travel = 0;
    if (stick && (stick->axes & CU_TOUCH_AXES)) {
        const double x = (stick->axes & CU_TOUCH_AXIS_X) ? dx : 0, y = (stick->axes & CU_TOUCH_AXIS_Y) ? dy : 0;
        const double dead = stick->dead_zone > 0 ? stick->dead_zone : 0, reach = stick->reach;
        const double length = hypot(x, y);
        if (reach > dead && isfinite(reach) && isfinite(length) && length > dead) {
            const double scale = (fmin(length, reach) - dead) / (reach - dead) / length;
            vx = x * scale;
            vy = y * scale;
        }
        travel = stick->travel > 0 && isfinite(stick->travel) ? stick->travel : 0;
    }
    if (value_x) *value_x = vx;
    if (value_y) *value_y = vy;
    if (knob_x) *knob_x = vx * travel;
    if (knob_y) *knob_y = vy * travel;
    return vx != 0 || vy != 0;
}

bool cu_touch_stick_runs(const cu_touch_stick *stick, double dx, double dy, bool was_running) {
    if (!stick || !(stick->run_on > 0) || !cu_touch_stick_read(stick, dx, dy, NULL, NULL, NULL, NULL)) return false;
    const double x = (stick->axes & CU_TOUCH_AXIS_X) ? dx : 0, y = (stick->axes & CU_TOUCH_AXIS_Y) ? dy : 0;
    const double off = stick->run_off > 0 && stick->run_off < stick->run_on ? stick->run_off : stick->run_on;
    return hypot(x, y) >= (was_running ? off : stick->run_on);
}

static cu_touch_rect inflate(cu_touch_rect r, double by) {
    return (cu_touch_rect){r.x - by, r.y - by, r.w + 2 * by, r.h + 2 * by};
}

const cu_touch_layout *cu_touch_layout_pick(const cu_touch_layout *layouts, unsigned count, const char *context,
                                            cu_touch_posture posture, cu_touch_rect area) {
    if (!layouts || !context) return NULL;
    for (unsigned i = 0; i < count; ++i) {
        const cu_touch_layout *l = &layouts[i];
        if (!l->context || strcmp(l->context, context) != 0 || !(l->postures & posture)) continue;
        if (area.w + .5 < l->min_w || area.h + .5 < l->min_h) continue;
        return l;
    }
    return NULL;
}

double cu_touch_layout_scale(const cu_touch_layout *layout, cu_touch_rect area) {
    if (!layout || !(layout->reference > 0) || !(layout->max_scale > 1) || cu_touch_rect_empty(area)) return 1;
    const double scale = fmin(area.w, area.h) / layout->reference;
    return fmin(fmax(scale, 1), layout->max_scale);
}

// A size grown by the scale, up to the control's maximum (never below its
// size at scale 1).
static double grown(double size, double maximum, double scale) {
    if (!(maximum > size) || !(scale > 1)) return size;
    return fmin(size * scale, maximum);
}

cu_touch_rect cu_touch_control_frame(const cu_touch_control *c, const cu_touch_rect *regions, unsigned region_count,
                                     double scale) {
    const cu_touch_rect none = {0, 0, 0, 0};
    if (!c || !regions || c->region >= region_count || !(c->w > 0)) return none;
    const cu_touch_rect r = regions[c->region];
    if (cu_touch_rect_empty(r)) return none;
    if (!(scale >= 1)) scale = 1;
    const double w = grown(c->w, c->max_w, scale);
    const double h = c->h > 0 ? grown(c->h, c->max_h, scale) : w;
    const double cx = r.x + r.w * c->ax + c->ox * scale;
    const double cy = r.y + r.h * c->ay + c->oy * scale;
    cu_touch_rect f = {cx - w / 2, cy - h / 2, w, h};
    if (!(c->options & CU_TOUCH_MAY_OVERHANG)) {
        // Back inside the region; a control bigger than it keeps the region's
        // top left corner (and the checker reports it).
        f.x = fmax(r.x, fmin(f.x, r.x + r.w - w));
        f.y = fmax(r.y, fmin(f.y, r.y + r.h - h));
    }
    return f;
}

double cu_touch_layout_frames(const cu_touch_layout *layout, const cu_touch_rect *regions, unsigned region_count,
                              cu_touch_rect *frames) {
    if (!layout || !frames || (layout->count && !layout->controls)) return 1;
    const cu_touch_rect area = regions && region_count ? regions[0] : (cu_touch_rect){0, 0, 0, 0};
    const double scale = cu_touch_layout_scale(layout, area);
    for (unsigned i = 0; i < layout->count; ++i)
        frames[i] = cu_touch_control_frame(&layout->controls[i], regions, region_count, scale);
    return scale;
}

const cu_touch_control *cu_touch_layout_find(const cu_touch_layout *layout, const char *name) {
    if (!layout || !name) return NULL;
    for (unsigned i = 0; i < layout->count; ++i)
        if (layout->controls[i].name && strcmp(layout->controls[i].name, name) == 0) return &layout->controls[i];
    return NULL;
}

double cu_touch_layout_place(const cu_touch_layout *layout, const cu_touch_rect *regions, unsigned region_count,
                             cu_touch_placed *placed) {
    if (!layout || !placed || (layout->count && !layout->controls)) return 1;
    const cu_touch_rect none = {0, 0, 0, 0};
    const cu_touch_rect area = regions && region_count ? regions[0] : none;
    const double scale = cu_touch_layout_scale(layout, area);
    for (unsigned i = 0; i < layout->count; ++i) {
        const cu_touch_control *c = &layout->controls[i];
        placed[i] = (cu_touch_placed){c->name, c->action, c->kind,
                                      cu_touch_control_frame(c, regions, region_count, scale),
                                      regions && c->region < region_count ? regions[c->region] : none, c->options,
                                      c->flags};
    }
    return scale;
}

unsigned cu_touch_check(const cu_touch_placed *controls, unsigned count, double min_target, double gap,
                        const cu_touch_rect *keep_out, unsigned keep_out_count, cu_touch_issue *issues,
                        unsigned capacity) {
    if (!controls) return 0;
    unsigned found = 0;
#define CU_TOUCH_ISSUE(k, ia, ib)                                                    \
    do {                                                                             \
        if (issues && found < capacity) issues[found] = (cu_touch_issue){k, ia, ib}; \
        ++found;                                                                     \
    } while (0)
    const double slack = .5;   // rounding of fractional layouts
    for (unsigned i = 0; i < count; ++i) {
        const cu_touch_placed *c = &controls[i];
        if (!c->name || !*c->name) CU_TOUCH_ISSUE(CU_TOUCH_ISSUE_NAME, i, i);
        // A repeated name once, against its first use.
        for (unsigned j = 0; c->name && *c->name && j < i; ++j)
            if (controls[j].name && strcmp(controls[j].name, c->name) == 0) {
                CU_TOUCH_ISSUE(CU_TOUCH_ISSUE_NAME, i, j);
                break;
            }
        const cu_touch_rect f = c->frame, r = c->bounds;
        if (!isfinite(f.x) || !isfinite(f.y) || !isfinite(f.w) || !isfinite(f.h)) {
            CU_TOUCH_ISSUE(CU_TOUCH_ISSUE_OUTSIDE, i, i);
            continue;
        }
        if (cu_touch_rect_empty(f)) continue;
        if (!(c->options & CU_TOUCH_MAY_OVERHANG) &&
            (cu_touch_rect_empty(r) || f.x < r.x - slack || f.y < r.y - slack || f.x + f.w > r.x + r.w + slack ||
             f.y + f.h > r.y + r.h + slack))
            CU_TOUCH_ISSUE(CU_TOUCH_ISSUE_OUTSIDE, i, i);
        if (min_target > 0 && (f.w + slack < min_target || f.h + slack < min_target))
            CU_TOUCH_ISSUE(CU_TOUCH_ISSUE_SMALL, i, i);
        for (unsigned k = 0; keep_out && k < keep_out_count; ++k)
            if (cu_touch_rect_intersects(inflate(f, -slack), keep_out[k])) CU_TOUCH_ISSUE(CU_TOUCH_ISSUE_KEEP_OUT, i, k);
        if (c->options & CU_TOUCH_MAY_OVERLAP) continue;
        for (unsigned j = 0; j < i; ++j) {
            const cu_touch_placed *o = &controls[j];
            const cu_touch_rect g = o->frame;
            if ((o->options & CU_TOUCH_MAY_OVERLAP) || cu_touch_rect_empty(g)) continue;
            bool close;
            if ((c->options & CU_TOUCH_ROUND) && (o->options & CU_TOUCH_ROUND)) {
                const double dx = (f.x + f.w / 2) - (g.x + g.w / 2), dy = (f.y + f.h / 2) - (g.y + g.h / 2);
                close = sqrt(dx * dx + dy * dy) + slack < (fmin(f.w, f.h) + fmin(g.w, g.h)) / 2 + gap;
            } else {
                close = cu_touch_rect_intersects(inflate(f, (gap - slack) / 2), inflate(g, (gap - slack) / 2));
            }
            if (close) CU_TOUCH_ISSUE(CU_TOUCH_ISSUE_OVERLAP, i, j);
        }
    }
#undef CU_TOUCH_ISSUE
    return found;
}

unsigned cu_touch_layout_check(const cu_touch_layout *layout, const cu_touch_rect *regions, unsigned region_count,
                               double min_target, double gap, const cu_touch_rect *keep_out, unsigned keep_out_count,
                               cu_touch_issue *issues, unsigned capacity) {
    if (!layout || !layout->count || !layout->controls) return 0;
    cu_touch_placed *placed = malloc(layout->count * sizeof *placed);
    if (!placed) return 0;
    cu_touch_layout_place(layout, regions, region_count, placed);
    const unsigned found =
        cu_touch_check(placed, layout->count, min_target, gap, keep_out, keep_out_count, issues, capacity);
    free(placed);
    return found;
}

void cu_touch_issue_describe(const cu_touch_placed *controls, unsigned count, const char *context,
                             cu_touch_issue issue, char *out, unsigned capacity) {
    if (!out || !capacity) return;
    out[0] = 0;
    const char *a = controls && issue.a < count && controls[issue.a].name ? controls[issue.a].name : "(unnamed)";
    const char *b = controls && issue.b < count && controls[issue.b].name ? controls[issue.b].name : "(unnamed)";
    const char *prefix = context ? context : "", *colon = context ? ": " : "";
    switch (issue.kind) {
        case CU_TOUCH_ISSUE_OUTSIDE: snprintf(out, capacity, "%s%s%s reaches past its region", prefix, colon, a); break;
        case CU_TOUCH_ISSUE_OVERLAP: snprintf(out, capacity, "%s%s%s overlaps %s", prefix, colon, a, b); break;
        case CU_TOUCH_ISSUE_SMALL:
            snprintf(out, capacity, "%s%s%s is smaller than the minimum target", prefix, colon, a);
            break;
        case CU_TOUCH_ISSUE_KEEP_OUT:
            snprintf(out, capacity, "%s%s%s covers keep-out area %u", prefix, colon, a, issue.b);
            break;
        case CU_TOUCH_ISSUE_NAME:
            if (issue.a == issue.b) snprintf(out, capacity, "%s%scontrol %u has no name", prefix, colon, issue.a);
            else snprintf(out, capacity, "%s%s%s is named twice", prefix, colon, a);
            break;
    }
}

// Sizes in points and safe-area insets, as the Simulator reports them.
static const cu_touch_screen screens[] = {
    {"iPhone SE", 667, 375, 0, 0, 0, 0, CU_TOUCH_LANDSCAPE},
    {"iPhone 16", 852, 393, 0, 59, 21, 59, CU_TOUCH_LANDSCAPE},
    {"iPhone 16 Pro Max", 956, 440, 0, 62, 21, 62, CU_TOUCH_LANDSCAPE},
    {"iPad mini", 1133, 744, 24, 0, 20, 0, CU_TOUCH_LANDSCAPE},
    {"iPad 11-inch", 1180, 820, 24, 0, 20, 0, CU_TOUCH_LANDSCAPE},
    {"iPad 13-inch", 1376, 1032, 24, 0, 20, 0, CU_TOUCH_LANDSCAPE},
    {"iPhone SE portrait", 375, 667, 20, 0, 0, 0, CU_TOUCH_PORTRAIT},
    {"iPhone 16 portrait", 393, 852, 59, 0, 34, 0, CU_TOUCH_PORTRAIT},
    {"iPhone 16 Pro Max portrait", 440, 956, 62, 0, 34, 0, CU_TOUCH_PORTRAIT},
    {"iPad mini portrait", 744, 1133, 24, 0, 20, 0, CU_TOUCH_PORTRAIT},
    // The Duo reports no safe area at the top or the sides, and 34 points of
    // home indicator at the bottom.
    {"iPhone Duo cover", 678, 466, 0, 0, 34, 0, CU_TOUCH_COVER},
    {"iPhone Duo open", 951, 669, 0, 0, 34, 0, CU_TOUCH_LANDSCAPE},
    {"iPhone Duo tabletop panel", 669, 476, 0, 0, 34, 0, CU_TOUCH_PANEL},
};

const cu_touch_screen *cu_touch_screens(unsigned *count) {
    if (count) *count = (unsigned)(sizeof(screens) / sizeof(*screens));
    return screens;
}

cu_touch_rect cu_touch_screen_safe_area(const cu_touch_screen *s) {
    if (!s) return (cu_touch_rect){0, 0, 0, 0};
    return (cu_touch_rect){s->left, s->top, s->w - s->left - s->right, s->h - s->top - s->bottom};
}
