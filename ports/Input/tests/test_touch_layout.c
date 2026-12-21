// Host tests for the shared touch layout format (cu_touch_layout.c).
#include "CUTouchLayout.h"
#include "cu_test.h"

#include <string.h>

enum { JUMP, CROUCH, PAUSE, STICK };

// A small gameplay layout: two thumb buttons from the right edge, pause in
// the top right corner, a stick on the left.
static const cu_touch_control gameplay_controls[] = {
    {"jump", JUMP, CU_TOUCH_BUTTON, 0, 1, .5f, -40, 0, 54, 0, 72, 0, 0, 0},
    {"crouch", CROUCH, CU_TOUCH_BUTTON, 0, 1, .5f, -110, 0, 54, 0, 0, 0, 0, 0},
    {"pause", PAUSE, CU_TOUCH_BUTTON, 0, 1, 0, -24, 24, 40, 0, 0, 0, 0, 0},
    {"stick", STICK, CU_TOUCH_STICK, 0, .16f, .72f, 0, 0, 132, 0, 0, 0, CU_TOUCH_MAY_OVERLAP, 0},
};
// The same situation on a split panel: the pause button sits in region 1
// (the panel's toolbar row).
static const cu_touch_control panel_controls[] = {
    {"jump", JUMP, CU_TOUCH_BUTTON, 0, 1, .5f, -40, 0, 54, 0, 0, 0, 0, 0},
    {"pause", PAUSE, CU_TOUCH_BUTTON, 1, .5f, .5f, 0, 0, 44, 0, 0, 0, 0, 0},
};
static const cu_touch_layout layouts[] = {
    {"gameplay", CU_TOUCH_PANEL, 0, 0, 0, 0, panel_controls, 2},
    {"gameplay", CU_TOUCH_LANDSCAPE | CU_TOUCH_COVER, 600, 0, 375, 1.5f, gameplay_controls, 4},
    {"gameplay", CU_TOUCH_LANDSCAPE | CU_TOUCH_COVER, 0, 0, 0, 0, gameplay_controls, 4},
};

static void test_pick(void) {
    const cu_touch_rect wide = {0, 0, 800, 375}, narrow = {0, 0, 500, 300};
    CU_CHECK(cu_touch_layout_pick(layouts, 3, "gameplay", CU_TOUCH_LANDSCAPE, wide) == &layouts[1]);
    CU_CHECK(cu_touch_layout_pick(layouts, 3, "gameplay", CU_TOUCH_COVER, narrow) == &layouts[2]);
    CU_CHECK(cu_touch_layout_pick(layouts, 3, "gameplay", CU_TOUCH_PANEL, narrow) == &layouts[0]);
    CU_CHECK(cu_touch_layout_pick(layouts, 3, "menu", CU_TOUCH_LANDSCAPE, wide) == NULL);
    CU_CHECK(cu_touch_layout_pick(layouts, 3, "gameplay", CU_TOUCH_PORTRAIT, wide) == NULL);
    CU_CHECK(cu_touch_layout_pick(NULL, 3, "gameplay", CU_TOUCH_PORTRAIT, wide) == NULL);
}

static void test_frames(void) {
    const cu_touch_rect area = {10, 20, 600, 300};
    cu_touch_rect f[4];
    // No reference: scale 1, sizes and offsets in points.
    CU_CHECK(cu_touch_layout_frames(&layouts[2], &area, 1, f) == 1);
    CU_CHECK_NEAR(f[0].x, 10 + 600 - 40 - 27, 1e-9);
    CU_CHECK_NEAR(f[0].y, 20 + 150 - 27, 1e-9);
    CU_CHECK_NEAR(f[0].w, 54, 1e-9);
    CU_CHECK_NEAR(f[0].h, 54, 1e-9);   // h 0: square
    CU_CHECK_NEAR(f[1].x, 10 + 600 - 110 - 27, 1e-9);
    CU_CHECK_NEAR(f[2].x, 10 + 600 - 24 - 20, 1e-9);
    CU_CHECK_NEAR(f[2].y, 20 + 24 - 20, 1e-9);
    CU_CHECK_NEAR(f[3].x, 10 + 96 - 66, 1e-4);
    // In a lower area the stick would reach past the bottom edge: moved back inside.
    const cu_touch_rect low = {0, 0, 600, 200};
    cu_touch_layout_frames(&layouts[2], &low, 1, f);
    CU_CHECK_NEAR(f[3].y, 200 - 132, 1e-9);

    // Growth: a 750 x 450 area is 1.2 times the 375-point reference.
    const cu_touch_rect big = {0, 0, 750, 450};
    CU_CHECK_NEAR(cu_touch_layout_frames(&layouts[1], &big, 1, f), 1.2, 1e-9);
    CU_CHECK_NEAR(f[0].w, 54 * 1.2, 1e-6);           // grows, below its 72-point maximum
    CU_CHECK_NEAR(f[1].w, 54, 1e-9);                 // no maximum: keeps its size
    CU_CHECK_NEAR(f[1].x + 27, 750 - 110 * 1.2, 1e-4);   // offsets scale, so the cluster keeps its shape
    const cu_touch_rect huge = {0, 0, 1400, 1000};
    CU_CHECK_NEAR(cu_touch_layout_frames(&layouts[1], &huge, 1, f), 1.5, 1e-9);   // max_scale
    CU_CHECK_NEAR(f[0].w, 72, 1e-6);                 // capped at max_w
    const cu_touch_rect small = {0, 0, 620, 300};
    CU_CHECK(cu_touch_layout_scale(&layouts[1], small) == 1);   // never below 1

    // Regions: a control in a missing or empty region is hidden.
    const cu_touch_rect regions[2] = {{0, 0, 400, 200}, {0, 200, 400, 60}};
    cu_touch_rect p[2];
    cu_touch_layout_frames(&layouts[0], regions, 2, p);
    CU_CHECK_NEAR(p[1].x, 200 - 22, 1e-9);
    CU_CHECK_NEAR(p[1].y, 230 - 22, 1e-9);
    cu_touch_layout_frames(&layouts[0], regions, 1, p);
    CU_CHECK(cu_touch_rect_empty(p[1]) && !cu_touch_rect_empty(p[0]));
    CU_CHECK(cu_touch_layout_find(&layouts[0], "pause") == &panel_controls[1]);
    CU_CHECK(cu_touch_layout_find(&layouts[0], "crouch") == NULL);
}

static void test_check(void) {
    const cu_touch_rect area = {0, 0, 667, 375};
    cu_touch_issue issues[8];
    // Pause is 40 points: fine at 40, too small at 44.
    CU_CHECK(cu_touch_layout_check(&layouts[2], &area, 1, 40, 4, NULL, 0, issues, 8) == 0);
    unsigned n = cu_touch_layout_check(&layouts[2], &area, 1, 44, 4, NULL, 0, issues, 8);
    CU_CHECK(n == 1 && issues[0].kind == CU_TOUCH_ISSUE_SMALL && issues[0].a == 2);
    // Jump and crouch are 70 points apart, centre to centre: 16 points clear.
    CU_CHECK(cu_touch_layout_check(&layouts[2], &area, 1, 40, 20, NULL, 0, issues, 8) == 1 &&
             issues[0].kind == CU_TOUCH_ISSUE_OVERLAP && issues[0].a == 1 && issues[0].b == 0);
    // A keep-out rectangle in the top right corner.
    const cu_touch_rect corner = {600, 0, 67, 60};
    n = cu_touch_layout_check(&layouts[2], &area, 1, 40, 4, &corner, 1, issues, 8);
    CU_CHECK(n == 1 && issues[0].kind == CU_TOUCH_ISSUE_KEEP_OUT && issues[0].a == 2 && issues[0].b == 0);
    char text[96];
    cu_touch_placed placed[4];
    CU_CHECK(cu_touch_layout_place(&layouts[2], &area, 1, placed) == 1);
    CU_CHECK(strcmp(placed[2].name, "pause") == 0 && placed[2].action == PAUSE && placed[3].kind == CU_TOUCH_STICK);
    CU_CHECK(placed[2].bounds.w == 667 && (placed[3].options & CU_TOUCH_MAY_OVERLAP));
    cu_touch_issue_describe(placed, 4, layouts[2].context, issues[0], text, sizeof text);
    CU_CHECK(strcmp(text, "gameplay: pause covers keep-out area 0") == 0);
    cu_touch_issue_describe(placed, 4, NULL, issues[0], text, sizeof text);
    CU_CHECK(strcmp(text, "pause covers keep-out area 0") == 0);

    // Placed controls a port computes itself are checked the same way: a key
    // outside its panel, and one hidden (empty frame) that is skipped.
    const cu_touch_rect panel = {0, 200, 400, 100};
    const cu_touch_placed computed[] = {
        {"accept", 1, CU_TOUCH_BUTTON, {300, 220, 60, 60}, panel, 0, 0},
        {"back", 2, CU_TOUCH_BUTTON, {370, 220, 60, 60}, panel, 0, 0},
        {"hidden", 3, CU_TOUCH_BUTTON, {0, 0, 0, 0}, panel, 0, 0},
    };
    n = cu_touch_check(computed, 3, 44, 4, NULL, 0, issues, 8);
    CU_CHECK(n == 1 && issues[0].kind == CU_TOUCH_ISSUE_OUTSIDE && issues[0].a == 1);

    // Too small an area: the 132-point stick does not fit 100 points of height.
    const cu_touch_rect tiny = {0, 0, 300, 100};
    n = cu_touch_layout_check(&layouts[2], &tiny, 1, 40, 4, NULL, 0, issues, 8);
    int outside = 0;
    for (unsigned i = 0; i < n && i < 8; ++i) outside += issues[i].kind == CU_TOUCH_ISSUE_OUTSIDE && issues[i].a == 3;
    CU_CHECK(outside == 1);

    // Round controls are checked by distance: two 50-point discs whose boxes
    // overlap at the corners are still 6 points apart.
    const cu_touch_control discs[] = {
        {"a", 0, CU_TOUCH_BUTTON, 0, 0, 0, 100, 100, 50, 0, 0, 0, CU_TOUCH_ROUND, 0},
        {"b", 0, CU_TOUCH_BUTTON, 0, 0, 0, 140, 140, 50, 0, 0, 0, CU_TOUCH_ROUND, 0},
    };
    cu_touch_layout pair = {"gameplay", CU_TOUCH_ANY_POSTURE, 0, 0, 0, 0, discs, 2};
    CU_CHECK(cu_touch_layout_check(&pair, &area, 1, 44, 4, NULL, 0, issues, 8) == 0);
    CU_CHECK(cu_touch_layout_check(&pair, &area, 1, 44, 8, NULL, 0, issues, 8) == 1);
    const cu_touch_control boxes[] = {
        {"a", 0, CU_TOUCH_BUTTON, 0, 0, 0, 100, 100, 50, 0, 0, 0, 0, 0},
        {"b", 0, CU_TOUCH_BUTTON, 0, 0, 0, 140, 140, 50, 0, 0, 0, CU_TOUCH_ROUND, 0},
    };
    pair.controls = boxes;
    CU_CHECK(cu_touch_layout_check(&pair, &area, 1, 44, 4, NULL, 0, issues, 8) == 1);

    // Names: missing and repeated.
    const cu_touch_control named[] = {
        {"a", 0, CU_TOUCH_BUTTON, 0, .2f, .5f, 0, 0, 44, 0, 0, 0, 0, 0},
        {"a", 0, CU_TOUCH_BUTTON, 0, .5f, .5f, 0, 0, 44, 0, 0, 0, 0, 0},
        {NULL, 0, CU_TOUCH_BUTTON, 0, .8f, .5f, 0, 0, 44, 0, 0, 0, 0, 0},
    };
    const cu_touch_layout names = {"menu", CU_TOUCH_ANY_POSTURE, 0, 0, 0, 0, named, 3};
    n = cu_touch_layout_check(&names, &area, 1, 44, 4, NULL, 0, issues, 8);
    CU_CHECK(n == 2 && issues[0].kind == CU_TOUCH_ISSUE_NAME && issues[0].a == 1 && issues[0].b == 0 &&
             issues[1].kind == CU_TOUCH_ISSUE_NAME && issues[1].a == 2);
    // Capacity: the count is complete even when the buffer is not.
    CU_CHECK(cu_touch_layout_check(&names, &area, 1, 44, 4, NULL, 0, issues, 1) == 2);
}

static void test_screens(void) {
    unsigned count = 0;
    const cu_touch_screen *s = cu_touch_screens(&count);
    CU_CHECK(count >= 13);
    int cover = 0, panel = 0;
    for (unsigned i = 0; i < count; ++i) {
        const cu_touch_rect safe = cu_touch_screen_safe_area(&s[i]);
        CU_CHECK(safe.w > 300 && safe.h > 300 && safe.x >= 0 && safe.y >= 0);
        CU_CHECK(s[i].posture & CU_TOUCH_ANY_POSTURE);
        cover += s[i].posture == CU_TOUCH_COVER;
        panel += s[i].posture == CU_TOUCH_PANEL;
    }
    CU_CHECK(cover == 1 && panel == 1);
    const cu_touch_rect se = cu_touch_screen_safe_area(&s[0]);
    CU_CHECK(se.w == 667 && se.h == 375);
}

// Review fixes: one tolerance for boxes, NaN frames, one issue per repeated
// name, describe() on an unknown kind, a malformed table.
static void test_check_edges(void) {
    const cu_touch_rect bounds = {0, 0, 400, 400};
    cu_touch_placed boxes[2] = {{"a", 0, CU_TOUCH_BUTTON, {0, 0, 50, 50}, bounds, 0, 0},
                                {"b", 0, CU_TOUCH_BUTTON, {53.2, 0, 50, 50}, bounds, 0, 0}};
    cu_touch_issue issues[8];
    CU_CHECK(cu_touch_check(boxes, 2, 44, 4, NULL, 0, issues, 8) == 1);    // 3.2 apart, gap 4
    boxes[1].frame.x = 53.6;
    CU_CHECK(cu_touch_check(boxes, 2, 44, 4, NULL, 0, issues, 8) == 0);    // within the half-point slack
    boxes[1].frame.x = NAN;
    unsigned n = cu_touch_check(boxes, 2, 44, 4, NULL, 0, issues, 8);
    CU_CHECK(n == 1 && issues[0].kind == CU_TOUCH_ISSUE_OUTSIDE && issues[0].a == 1);
    cu_touch_placed named[3] = {{"x", 0, CU_TOUCH_BUTTON, {0, 0, 50, 50}, bounds, 0, 0},
                                {"x", 0, CU_TOUCH_BUTTON, {100, 0, 50, 50}, bounds, 0, 0},
                                {"x", 0, CU_TOUCH_BUTTON, {200, 0, 50, 50}, bounds, 0, 0}};
    CU_CHECK(cu_touch_check(named, 3, 44, 4, NULL, 0, issues, 8) == 2);
    char text[32] = "stale";
    cu_touch_issue_describe(named, 3, NULL, (cu_touch_issue){(cu_touch_issue_kind)99, 0, 0}, text, sizeof text);
    CU_CHECK(text[0] == 0);
    const cu_touch_layout broken = {"gameplay", CU_TOUCH_ANY_POSTURE, 0, 0, 0, 0, NULL, 3};
    cu_touch_rect frames[3];
    CU_CHECK(cu_touch_layout_check(&broken, &bounds, 1, 44, 4, NULL, 0, issues, 8) == 0);
    CU_CHECK(cu_touch_layout_frames(&broken, &bounds, 1, frames) == 1);
}

int main(void) {
    test_pick();
    test_frames();
    test_check();
    test_check_edges();
    test_screens();
    return CU_TEST_RESULT("touch layout");
}
