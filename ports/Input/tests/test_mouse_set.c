// Host tests for merging buttons across several GameController mice
// (include/CUMouseSet.h).
#include "CUMouseSet.h"
#include "cu_test.h"

static int motion_mouse, button_mouse, other_mouse;

// One physical mouse as two devices: motion arrives on one, buttons on the
// other, and the system's "current" mouse moves between them mid-click.
static void test_click_across_devices(void) {
    cu_mouse_set set;
    cu_mouse_set_reset(&set);
    CU_CHECK(cu_mouse_set_held(&set) == 0);
    CU_CHECK(cu_mouse_set_button(&set, &button_mouse, 0, true) == 1);  // Press reaches the app.
    CU_CHECK(cu_mouse_set_device_held(&set, &button_mouse) == 1);
    CU_CHECK(cu_mouse_set_device_held(&set, &motion_mouse) == 0);
    CU_CHECK(cu_mouse_set_held(&set) == 1);                            // Motion on the other device changes nothing.
    CU_CHECK(cu_mouse_set_button(&set, &button_mouse, 0, false) == 1); // The release reaches the app too.
    CU_CHECK(cu_mouse_set_held(&set) == 0);
}

// Both devices report the same press: one press and one release overall.
static void test_duplicate_reports(void) {
    cu_mouse_set set;
    cu_mouse_set_reset(&set);
    CU_CHECK(cu_mouse_set_button(&set, &motion_mouse, 0, true) == 1);
    CU_CHECK(cu_mouse_set_button(&set, &button_mouse, 0, true) == 0);
    CU_CHECK(cu_mouse_set_button(&set, &motion_mouse, 0, false) == 0); // Still held by the other.
    CU_CHECK(cu_mouse_set_held(&set) == 1);
    CU_CHECK(cu_mouse_set_button(&set, &button_mouse, 0, false) == 1);
    CU_CHECK(cu_mouse_set_held(&set) == 0);
    // Releases without a press, and repeats, change nothing.
    CU_CHECK(cu_mouse_set_button(&set, &other_mouse, 1, false) == 0);
    CU_CHECK(cu_mouse_set_button(&set, &other_mouse, 1, true) == 2);
    CU_CHECK(cu_mouse_set_button(&set, &other_mouse, 1, true) == 0);
    CU_CHECK(cu_mouse_set_button(&set, &other_mouse, 31, true) == 1u << 31);
    CU_CHECK(cu_mouse_set_button(&set, &other_mouse, 32, true) == 0);
    CU_CHECK(cu_mouse_set_button(&set, NULL, 0, true) == 0);
}

// A device going away releases only what no other device holds.
static void test_remove(void) {
    cu_mouse_set set;
    cu_mouse_set_reset(&set);
    cu_mouse_set_button(&set, &motion_mouse, 0, true);
    cu_mouse_set_button(&set, &motion_mouse, 1, true);
    cu_mouse_set_button(&set, &button_mouse, 0, true);
    CU_CHECK(cu_mouse_set_remove(&set, &motion_mouse) == 2);
    CU_CHECK(cu_mouse_set_held(&set) == 1);
    CU_CHECK(cu_mouse_set_remove(&set, &motion_mouse) == 0);
    CU_CHECK(cu_mouse_set_remove(&set, &button_mouse) == 1);
    CU_CHECK(cu_mouse_set_remove(&set, NULL) == 0);
    CU_CHECK(cu_mouse_set_held(&set) == 0);
}

// More devices than slots: the extra one is ignored, and freed slots are reused.
static void test_capacity(void) {
    static int devices[CU_MOUSE_SET_DEVICES + 1];
    cu_mouse_set set;
    cu_mouse_set_reset(&set);
    for (unsigned i = 0; i < CU_MOUSE_SET_DEVICES; ++i) cu_mouse_set_button(&set, &devices[i], 2, true);
    CU_CHECK(cu_mouse_set_button(&set, &devices[CU_MOUSE_SET_DEVICES], 0, true) == 0);
    CU_CHECK(cu_mouse_set_held(&set) == 4);
    cu_mouse_set_button(&set, &devices[0], 2, false);
    CU_CHECK(cu_mouse_set_button(&set, &devices[CU_MOUSE_SET_DEVICES], 0, true) == 1);
    CU_CHECK(cu_mouse_set_held(&set) == 5);
}

int main(void) {
    test_click_across_devices();
    test_duplicate_reports();
    test_remove();
    test_capacity();
    return CU_TEST_RESULT("test_mouse_set");
}
