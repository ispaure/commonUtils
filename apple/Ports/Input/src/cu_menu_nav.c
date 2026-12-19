// Pure C menu navigation core. See include/CUMenuNavigation.h.
#include "CUMenuNavigation.h"

#include <string.h>

#define CU_MENU_EVENT_COUNT 14u

void cu_menu_nav_config_default(cu_menu_nav_config *config) {
    memset(config, 0, sizeof *config);
    config->stick_threshold = CU_MENU_STICK_THRESHOLD;
    config->repeat_delay = 0;
    config->repeat_interval = 0;
    config->repeat_mask = CU_MENU_DIRECTIONS;
    config->event_mask = CU_MENU_BASIC;
}

void cu_menu_nav_reset(cu_menu_nav_state *state) {
    memset(state, 0, sizeof *state);
}

uint32_t cu_menu_nav_held(const cu_menu_nav_config *config, uint32_t buttons, float stick_x, float stick_y) {
    const float t = config ? config->stick_threshold : CU_MENU_STICK_THRESHOLD;
    uint32_t held = buttons;
    if (stick_y > t) held |= CU_MENU_UP;
    if (stick_y < -t) held |= CU_MENU_DOWN;
    if (stick_x < -t) held |= CU_MENU_LEFT;
    if (stick_x > t) held |= CU_MENU_RIGHT;
    return held;
}

uint32_t cu_menu_nav_step(cu_menu_nav_state *state, const cu_menu_nav_config *config, uintptr_t device,
                          uint32_t held, double now, bool *device_changed) {
    const bool changed = device != state->device;
    if (device_changed) *device_changed = changed;
    const uint32_t pressed = changed ? 0 : held & ~state->held;
    uint32_t repeated = 0;
    const bool repeats = config && config->repeat_delay > 0 && config->repeat_interval > 0;
    // Buttons held across a device change never fire until released.
    state->suppressed = changed ? held : state->suppressed & held;
    for (unsigned i = 0; i < CU_MENU_EVENT_COUNT; ++i) {
        const uint32_t bit = 1u << i;
        if (!(held & bit) || (state->suppressed & bit)) {
            state->repeating &= ~bit;
            continue;
        }
        if (pressed & bit) {
            state->held_since[i] = now;
            state->last_repeat[i] = now;
            state->repeating &= ~bit;
            continue;
        }
        if (!repeats || !(config->repeat_mask & bit)) continue;
        const double wait = (state->repeating & bit) ? config->repeat_interval : config->repeat_delay;
        const double since = (state->repeating & bit) ? state->last_repeat[i] : state->held_since[i];
        if (now - since >= wait) {
            repeated |= bit;
            state->repeating |= bit;
            state->last_repeat[i] = now;
        }
    }
    state->device = device;
    state->held = held;
    const uint32_t mask = config ? config->event_mask : CU_MENU_BASIC;
    return (pressed | repeated) & mask;
}

uint32_t cu_menu_nav_first(uint32_t pressed) {
    static const uint32_t order[] = {CU_MENU_BACK, CU_MENU_ACTIVATE, CU_MENU_UP, CU_MENU_DOWN, CU_MENU_LEFT,
                                     CU_MENU_RIGHT};
    for (unsigned i = 0; i < sizeof order / sizeof *order; ++i)
        if (pressed & order[i]) return order[i];
    for (unsigned i = 0; i < 32; ++i)
        if (pressed & (1u << i)) return 1u << i;
    return 0;
}

uint32_t cu_menu_key_event(long hid_usage) {
    switch (hid_usage) {
        case 0x52: return CU_MENU_UP;       // UIKeyboardHIDUsageKeyboardUpArrow
        case 0x51: return CU_MENU_DOWN;     // UIKeyboardHIDUsageKeyboardDownArrow
        case 0x50: return CU_MENU_LEFT;     // UIKeyboardHIDUsageKeyboardLeftArrow
        case 0x4F: return CU_MENU_RIGHT;    // UIKeyboardHIDUsageKeyboardRightArrow
        case 0x28:                          // UIKeyboardHIDUsageKeyboardReturnOrEnter
        case 0x58: return CU_MENU_ACTIVATE; // UIKeyboardHIDUsageKeypadEnter
        case 0x29: return CU_MENU_BACK;     // UIKeyboardHIDUsageKeyboardEscape
        default: return 0;
    }
}
