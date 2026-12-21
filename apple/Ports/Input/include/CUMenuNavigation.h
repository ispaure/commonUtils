// Menu navigation from a game controller or hardware keyboard.
//
// - cu_menu_nav_*: the pure C edge-detection core, ports/Input/include/CUMenuNav.h.
// - CUMenuNavigation (Objective-C): samples the current extended gamepad,
//   optionally from its own display link, and dispatches one event per frame
//   in NOLF2's priority order.
// - CUMenuKeyboard (Objective-C): arrow / Return / keypad Enter / Escape
//   mapping for -pressesBegan:, with held-key repeat suppression.
#ifndef CU_MENU_NAVIGATION_H
#define CU_MENU_NAVIGATION_H

#include "CUInputBase.h"
#include "CUMenuNav.h"   // the cu_menu_nav_* core (ports/Input)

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
