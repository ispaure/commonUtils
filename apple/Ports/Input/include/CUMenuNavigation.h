// Menu navigation from a game controller or hardware keyboard.
//
// - cu_menu_nav_*: a pure C edge-detection core (src/cu_menu_nav.c). A held
//   mask per frame becomes edge-triggered events; the first frame on a new
//   device never fires (a press that changed devices cannot select anything),
//   exactly like NOLF2's launcher. Optional auto-repeat (off by default).
// - CUMenuNavigation (Objective-C): samples the current extended gamepad,
//   optionally from its own display link, and dispatches one event per frame
//   in NOLF2's priority order.
// - CUMenuKeyboard (Objective-C): arrow / Return / keypad Enter / Escape
//   mapping for -pressesBegan:, with held-key repeat suppression.
#ifndef CU_MENU_NAVIGATION_H
#define CU_MENU_NAVIGATION_H

#include "CUInputBase.h"

CU_EXTERN_C_BEGIN
CU_INPUT_ASSUME_NONNULL_BEGIN

// Event bits. The first six match NOLF2's launcher bits (A=1, B=2, up=4,
// down=8, left=16, right=32).
enum {
    CU_MENU_ACTIVATE = 1u << 0,  // A / Return / keypad Enter.
    CU_MENU_BACK = 1u << 1,      // B / Escape.
    CU_MENU_UP = 1u << 2,
    CU_MENU_DOWN = 1u << 3,
    CU_MENU_LEFT = 1u << 4,
    CU_MENU_RIGHT = 1u << 5,
    CU_MENU_PREVIOUS = 1u << 6,  // Left shoulder.
    CU_MENU_NEXT = 1u << 7,      // Right shoulder.
    CU_MENU_PAGE_PREVIOUS = 1u << 8, // Left trigger.
    CU_MENU_PAGE_NEXT = 1u << 9,     // Right trigger.
    CU_MENU_ALTERNATE = 1u << 10,    // X.
    CU_MENU_DETAIL = 1u << 11,       // Y.
    CU_MENU_MENU = 1u << 12,         // Menu button.
    CU_MENU_OPTIONS = 1u << 13,      // Options / View button.
    CU_MENU_DIRECTIONS = CU_MENU_UP | CU_MENU_DOWN | CU_MENU_LEFT | CU_MENU_RIGHT,
    // NOLF2 dispatches only these six; the others are opt-in.
    CU_MENU_BASIC = CU_MENU_ACTIVATE | CU_MENU_BACK | CU_MENU_DIRECTIONS
};

#define CU_MENU_STICK_THRESHOLD 0.65f // NOLF2: |stick| strictly above .65.

typedef struct cu_menu_nav_config {
    float stick_threshold; // .65.
    double repeat_delay;    // Seconds before a held event repeats. 0 = no repeat (NOLF2).
    double repeat_interval; // Seconds between repeats. 0 = no repeat.
    uint32_t repeat_mask;   // Events that may repeat. CU_MENU_DIRECTIONS.
    uint32_t event_mask;    // Events reported. CU_MENU_BASIC.
} cu_menu_nav_config;

typedef struct cu_menu_nav_state {
    uintptr_t device; // Opaque identity of the sampled device; 0 = none.
    uint32_t held;
    uint32_t repeating;
    uint32_t suppressed; // Held across a device change: no repeat until released.
    double held_since[14];
    double last_repeat[14];
} cu_menu_nav_state;

CU_EXPORT void cu_menu_nav_config_default(cu_menu_nav_config *config);
CU_EXPORT void cu_menu_nav_reset(cu_menu_nav_state *state);

// Held mask from digital buttons (CU_MENU_* bits, d-pad included) plus the
// left stick (GameController convention: +y up). Stick directions use strict
// comparisons against the threshold.
CU_EXPORT uint32_t cu_menu_nav_held(const cu_menu_nav_config *CU_INPUT_NULLABLE config, uint32_t buttons, float stick_x, float stick_y);

// One frame. Returns the newly pressed (and repeated) events, masked by
// event_mask. When `device` differs from the previous frame's, returns 0,
// adopts the new held mask, and sets *device_changed (may be NULL).
// `now` is any monotonic clock in seconds; it matters only for repeat.
CU_EXPORT uint32_t cu_menu_nav_step(cu_menu_nav_state *state, const cu_menu_nav_config *CU_INPUT_NULLABLE config, uintptr_t device,
                                    uint32_t held, double now,
                                    bool *CU_INPUT_NULLABLE device_changed);

// The single event NOLF2 dispatches from a pressed mask: back, activate, up,
// down, left, right, then the remaining bits low to high. 0 if none.
CU_EXPORT uint32_t cu_menu_nav_first(uint32_t pressed);

// Keyboard HID usage -> event (arrows, Return, keypad Enter, Escape); 0 if
// unmapped. Usage values follow UIKeyboardHIDUsage.
CU_EXPORT uint32_t cu_menu_key_event(long hid_usage);

CU_INPUT_ASSUME_NONNULL_END
CU_EXTERN_C_END

#ifdef __OBJC__
#import <Foundation/Foundation.h>

@class GCExtendedGamepad, UIPress;

NS_ASSUME_NONNULL_BEGIN

typedef uint32_t CUMenuEvent;

// Main thread only.
@interface CUMenuNavigation : NSObject
@property(nonatomic) cu_menu_nav_config configuration;
// Called with the highest-priority pressed event of a frame (cu_menu_nav_first).
@property(nonatomic, copy, nullable) void (^handler)(CUMenuEvent event);
// Called on the frame the sampled device changes (including to nil), before
// any event; NOLF2 refreshes the per-controller settings page here.
@property(nonatomic, copy, nullable) void (^deviceChanged)(GCExtendedGamepad *_Nullable gamepad);
// Called every display-link frame before sampling (status lines, previews).
@property(nonatomic, copy, nullable) void (^tick)(CUMenuNavigation *navigation);
// When set and returning NO, the frame samples (state stays current) but
// dispatches nothing (NOLF2: while a view controller is presented).
@property(nonatomic, copy, nullable) BOOL (^shouldDispatch)(void);
@property(nonatomic, readonly, nullable) GCExtendedGamepad *gamepad; // Device of the last sample.
@property(nonatomic, readonly) uint32_t held;
@property(nonatomic, readonly) BOOL running;

// GCController.current.extendedGamepad, else the first controller with one.
+ (nullable GCExtendedGamepad *)currentGamepad;
+ (uint32_t)buttonsForGamepad:(nullable GCExtendedGamepad *)gamepad; // Digital CU_MENU_* bits.

// Samples `gamepad` once; returns the pressed mask and dispatches. Use when
// the app drives its own frame clock.
- (uint32_t)sampleGamepad:(nullable GCExtendedGamepad *)gamepad;
- (uint32_t)sampleCurrentGamepad;
// Own display link on the main run loop in common modes (NOLF2: 30 fps).
- (void)startWithPreferredFramesPerSecond:(NSInteger)framesPerSecond;
- (void)stop; // Stops the display link and resets state.
- (void)reset;
@end

// Hardware keyboard menu keys for a responder's -pressesBegan:.
@interface CUMenuKeyboard : NSObject
// HID usage (NSNumber) -> CU_MENU_* (NSNumber). Defaults: arrows, Return,
// keypad Enter, Escape.
@property(nonatomic, copy) NSDictionary<NSNumber *, NSNumber *> *keyMap;
// Calls handler once per newly pressed mapped key (a key already held does
// not repeat) and returns the presses it did not handle, for super.
- (NSSet<UIPress *> *)pressesBegan:(NSSet<UIPress *> *)presses handler:(void (^)(CUMenuEvent event))handler;
- (void)pressesEnded:(NSSet<UIPress *> *)presses;
- (void)pressesCancelled;
@end

NS_ASSUME_NONNULL_END
#endif

#endif
