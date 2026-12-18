// Host tests for the menu navigation core (src/cu_menu_nav.c) against
// NOLF2's launcher -sampleNavigation semantics.
#include "CUMenuNavigation.h"
#include "cu_test.h"

// Reference: NOLF2's held mask and edge rule, per frame.
typedef struct { uintptr_t pad; unsigned held; } ref_nav;
static unsigned ref_held(unsigned a, unsigned b, unsigned up, unsigned down, unsigned left, unsigned right,
                         float sx, float sy) {
    return (a ? 1u : 0u) | (b ? 2u : 0u) | (up || sy > .65 ? 4u : 0u) | (down || sy < -.65 ? 8u : 0u) |
           (left || sx < -.65 ? 16u : 0u) | (right || sx > .65 ? 32u : 0u);
}
static unsigned ref_step(ref_nav *nav, uintptr_t pad, unsigned held) {
    const int changed = pad != nav->pad;
    const unsigned pressed = changed ? 0 : held & ~nav->held;
    nav->pad = pad;
    nav->held = held;
    return pressed;
}
static unsigned ref_first(unsigned pressed) {
    if (pressed & 2) return 2;
    if (pressed & 1) return 1;
    if (pressed & 4) return 4;
    if (pressed & 8) return 8;
    if (pressed & 16) return 16;
    if (pressed & 32) return 32;
    return 0;
}

static void test_matches_nolf2(void) {
    cu_menu_nav_config config;
    cu_menu_nav_config_default(&config);
    CU_CHECK(config.stick_threshold == .65f && config.repeat_delay == 0 && config.event_mask == CU_MENU_BASIC);
    cu_menu_nav_state state;
    cu_menu_nav_reset(&state);
    ref_nav reference = {0, 0};
    const uintptr_t pads[] = {0, 0x1000, 0x2000};
    uintptr_t pad = 0;
    for (int frame = 0; frame < 50000; ++frame) {
        if (cu_test_random(0, 1) < .02) pad = pads[(int)cu_test_random(0, 3)];
        unsigned bits[6];
        for (int i = 0; i < 6; ++i) bits[i] = pad && cu_test_random(0, 1) < .3;
        const float sx = pad ? (float)cu_test_random(-1, 1) : 0, sy = pad ? (float)cu_test_random(-1, 1) : 0;
        const unsigned expectedHeld = pad ? ref_held(bits[0], bits[1], bits[2], bits[3], bits[4], bits[5], sx, sy) : 0;
        const uint32_t buttons = (bits[0] ? CU_MENU_ACTIVATE : 0u) | (bits[1] ? CU_MENU_BACK : 0u) |
            (bits[2] ? CU_MENU_UP : 0u) | (bits[3] ? CU_MENU_DOWN : 0u) | (bits[4] ? CU_MENU_LEFT : 0u) |
            (bits[5] ? CU_MENU_RIGHT : 0u) | (pad && cu_test_random(0, 1) < .3 ? CU_MENU_NEXT : 0u);
        const uint32_t held = pad ? cu_menu_nav_held(&config, buttons, sx, sy) : 0;
        CU_CHECK((held & CU_MENU_BASIC) == expectedHeld);
        bool changed = false;
        const uint32_t pressed = cu_menu_nav_step(&state, &config, pad, held, frame / 30., &changed);
        const unsigned expected = ref_step(&reference, pad, expectedHeld);
        CU_CHECK(pressed == expected);
        CU_CHECK(cu_menu_nav_first(pressed) == ref_first(expected));
    }
}

static void test_edges_and_repeat(void) {
    cu_menu_nav_config config;
    cu_menu_nav_config_default(&config);
    cu_menu_nav_state state;
    cu_menu_nav_reset(&state);
    bool changed = false;
    // The first frame on a device never fires, even with A held.
    CU_CHECK(cu_menu_nav_step(&state, &config, 1, CU_MENU_ACTIVATE, 0, &changed) == 0 && changed);
    CU_CHECK(cu_menu_nav_step(&state, &config, 1, CU_MENU_ACTIVATE, .1, &changed) == 0 && !changed);
    CU_CHECK(cu_menu_nav_step(&state, &config, 1, 0, .2, NULL) == 0);
    CU_CHECK(cu_menu_nav_step(&state, &config, 1, CU_MENU_ACTIVATE, .3, NULL) == CU_MENU_ACTIVATE);
    // Strict threshold.
    CU_CHECK(cu_menu_nav_held(&config, 0, 0, .65f) == 0);
    CU_CHECK(cu_menu_nav_held(&config, 0, -.66f, .66f) == (CU_MENU_LEFT | CU_MENU_UP));
    // Extra events are masked unless enabled.
    CU_CHECK(cu_menu_nav_step(&state, &config, 1, CU_MENU_NEXT, .4, NULL) == 0);
    config.event_mask |= CU_MENU_NEXT;
    CU_CHECK(cu_menu_nav_step(&state, &config, 1, 0, .5, NULL) == 0);
    CU_CHECK(cu_menu_nav_step(&state, &config, 1, CU_MENU_NEXT, .6, NULL) == CU_MENU_NEXT);
    CU_CHECK(cu_menu_nav_first(CU_MENU_NEXT | CU_MENU_DOWN) == CU_MENU_DOWN);
    CU_CHECK(cu_menu_nav_first(CU_MENU_NEXT) == CU_MENU_NEXT);
    CU_CHECK(cu_menu_nav_first(CU_MENU_ACTIVATE | CU_MENU_BACK) == CU_MENU_BACK);
    // No repeat by default.
    cu_menu_nav_reset(&state);
    cu_menu_nav_step(&state, &config, 1, 0, 0, NULL);
    CU_CHECK(cu_menu_nav_step(&state, &config, 1, CU_MENU_DOWN, 1, NULL) == CU_MENU_DOWN);
    CU_CHECK(cu_menu_nav_step(&state, &config, 1, CU_MENU_DOWN, 5, NULL) == 0);
    // Repeat: delay .5, interval .25 (binary-exact times), directions only.
    config.repeat_delay = .5;
    config.repeat_interval = .25;
    cu_menu_nav_reset(&state);
    cu_menu_nav_step(&state, &config, 1, 0, 0, NULL);
    const uint32_t both = CU_MENU_DOWN | CU_MENU_ACTIVATE;
    CU_CHECK(cu_menu_nav_step(&state, &config, 1, both, 1, NULL) == both);
    CU_CHECK(cu_menu_nav_step(&state, &config, 1, both, 1.25, NULL) == 0);
    CU_CHECK(cu_menu_nav_step(&state, &config, 1, both, 1.5, NULL) == CU_MENU_DOWN);
    CU_CHECK(cu_menu_nav_step(&state, &config, 1, both, 1.625, NULL) == 0);
    CU_CHECK(cu_menu_nav_step(&state, &config, 1, both, 1.75, NULL) == CU_MENU_DOWN);
    CU_CHECK(cu_menu_nav_step(&state, &config, 1, 0, 2, NULL) == 0);
    CU_CHECK(cu_menu_nav_step(&state, &config, 1, CU_MENU_DOWN, 2.25, NULL) == CU_MENU_DOWN);
    CU_CHECK(cu_menu_nav_step(&state, &config, 1, CU_MENU_DOWN, 2.5, NULL) == 0);
    // A device change cancels repeat and swallows the frame.
    CU_CHECK(cu_menu_nav_step(&state, &config, 2, CU_MENU_DOWN, 3, &changed) == 0 && changed);
    CU_CHECK(cu_menu_nav_step(&state, &config, 2, CU_MENU_DOWN, 3.25, NULL) == 0);
    CU_CHECK(cu_menu_nav_step(&state, &config, 2, CU_MENU_DOWN, 4, NULL) == 0);
    CU_CHECK(cu_menu_nav_step(&state, &config, 2, 0, 4.25, NULL) == 0);
    CU_CHECK(cu_menu_nav_step(&state, &config, 2, CU_MENU_DOWN, 4.5, NULL) == CU_MENU_DOWN);
    // Keyboard usages.
    CU_CHECK(cu_menu_key_event(0x52) == CU_MENU_UP && cu_menu_key_event(0x51) == CU_MENU_DOWN);
    CU_CHECK(cu_menu_key_event(0x50) == CU_MENU_LEFT && cu_menu_key_event(0x4F) == CU_MENU_RIGHT);
    CU_CHECK(cu_menu_key_event(0x28) == CU_MENU_ACTIVATE && cu_menu_key_event(0x58) == CU_MENU_ACTIVATE);
    CU_CHECK(cu_menu_key_event(0x29) == CU_MENU_BACK && cu_menu_key_event(0x04) == 0);
}

int main(void) {
    test_matches_nolf2();
    test_edges_and_repeat();
    return CU_TEST_RESULT("test_menu_nav");
}
