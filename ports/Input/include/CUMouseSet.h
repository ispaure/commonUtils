// Merged buttons across several GameController mice. One physical mouse can
// appear as several GCMouse devices, and GCMouse.current moves between them
// as motion and buttons arrive. Listen to every mouse and merge their
// buttons here: a button is held while any device holds it, so a switch
// between devices never drops a held button or its release.
// Header-only: nothing to link. Not thread-safe; guard it with the caller's lock.
#ifndef CU_MOUSE_SET_H
#define CU_MOUSE_SET_H

#include "CUInputBase.h"

#include <string.h>

CU_EXTERN_C_BEGIN
CU_INPUT_ASSUME_NONNULL_BEGIN

// Devices are opaque pointers (a GCMouse). The set tracks up to
// CU_MOUSE_SET_DEVICES devices holding buttons at once and ignores presses
// from one beyond that. Up to 32 buttons per device.
#define CU_MOUSE_SET_DEVICES 16u
typedef struct cu_mouse_set {
    const void *CU_INPUT_NULLABLE device[CU_MOUSE_SET_DEVICES];
    unsigned held[CU_MOUSE_SET_DEVICES];
} cu_mouse_set;

static inline void cu_mouse_set_reset(cu_mouse_set *set) { memset(set, 0, sizeof *set); }

// Buttons held by any device.
static inline unsigned cu_mouse_set_held(const cu_mouse_set *set) {
    unsigned held = 0;
    for (unsigned i = 0; i < CU_MOUSE_SET_DEVICES; ++i) held |= set->held[i];
    return held;
}

static inline int cu_mouse_set_slot(const cu_mouse_set *set, const void *CU_INPUT_NULLABLE device) {
    for (unsigned i = 0; i < CU_MOUSE_SET_DEVICES; ++i)
        if (set->device[i] == device) return (int)i;
    return -1;
}

// Buttons this device holds.
static inline unsigned cu_mouse_set_device_held(const cu_mouse_set *set, const void *CU_INPUT_NULLABLE device) {
    const int slot = device ? cu_mouse_set_slot(set, device) : -1;
    return slot < 0 ? 0u : set->held[slot];
}

// A device reports button `index` pressed or released. Returns its bit when
// the merged state changed (the first press, or the release by the last
// device holding it), else 0.
static inline unsigned cu_mouse_set_button(cu_mouse_set *set, const void *CU_INPUT_NULLABLE device, unsigned index,
                                           bool pressed) {
    if (!device || index >= 32u) return 0;
    const unsigned bit = 1u << index;
    int slot = cu_mouse_set_slot(set, device);
    if (slot < 0) {
        if (!pressed) return 0;
        slot = cu_mouse_set_slot(set, NULL);
        if (slot < 0) return 0;
        set->device[slot] = device;
    }
    const unsigned before = cu_mouse_set_held(set);
    if (pressed) set->held[slot] |= bit;
    else set->held[slot] &= ~bit;
    if (!set->held[slot]) set->device[slot] = NULL;
    return (before ^ cu_mouse_set_held(set)) & bit;
}

// A device went away. Returns the buttons released because only it held them.
static inline unsigned cu_mouse_set_remove(cu_mouse_set *set, const void *CU_INPUT_NULLABLE device) {
    const int slot = device ? cu_mouse_set_slot(set, device) : -1;
    if (slot < 0) return 0;
    const unsigned before = cu_mouse_set_held(set);
    set->device[slot] = NULL;
    set->held[slot] = 0;
    return before & ~cu_mouse_set_held(set);
}

CU_INPUT_ASSUME_NONNULL_END
CU_EXTERN_C_END

#endif
