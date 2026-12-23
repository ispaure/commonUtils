// Hardware input device monitor: GameController extended gamepads, the
// coalesced GCKeyboard and GCMouse devices, with connect/disconnect
// notifications, raw mouse motion/buttons/scroll accumulation, a gamepad
// snapshot for C engines, a "hardware present" signal for auto-hiding touch
// overlays, a device status line, and a pointer-lock helper.
#ifndef CU_INPUT_DEVICES_H
#define CU_INPUT_DEVICES_H

#include "CUInputBase.h"

CU_EXTERN_C_BEGIN
CU_INPUT_ASSUME_NONNULL_BEGIN

// Device kinds (stable bit values, safe to record in diagnostics).
enum {
    CU_INPUT_KEYBOARD = 1u << 0,
    CU_INPUT_MOUSE = 1u << 1,
    CU_INPUT_GAMEPAD = 1u << 2
};

// Last input modality (stable values).
typedef enum CUInputKind {
    CU_INPUT_KIND_UNKNOWN = 0,
    CU_INPUT_KIND_FINGER = 1,
    CU_INPUT_KIND_CONTROLLER = 2,
    CU_INPUT_KIND_KEYBOARD_MOUSE = 3
} CUInputKind;

// Mouse button bits: 0 left, 1 right, 2 middle, 3.. auxiliary buttons.
enum {
    CU_MOUSE_LEFT = 1u << 0,
    CU_MOUSE_RIGHT = 1u << 1,
    CU_MOUSE_MIDDLE = 1u << 2,
    CU_MOUSE_AUX0 = 1u << 3
};
#define CU_MOUSE_MAX_BUTTONS 32u

// Gamepad button bits for CUGamepadState.
enum {
    CU_PAD_A = 1u << 0,
    CU_PAD_B = 1u << 1,
    CU_PAD_X = 1u << 2,
    CU_PAD_Y = 1u << 3,
    CU_PAD_UP = 1u << 4,
    CU_PAD_DOWN = 1u << 5,
    CU_PAD_LEFT = 1u << 6,
    CU_PAD_RIGHT = 1u << 7,
    CU_PAD_LEFT_SHOULDER = 1u << 8,
    CU_PAD_RIGHT_SHOULDER = 1u << 9,
    CU_PAD_LEFT_TRIGGER = 1u << 10,
    CU_PAD_RIGHT_TRIGGER = 1u << 11,
    CU_PAD_LEFT_STICK = 1u << 12,
    CU_PAD_RIGHT_STICK = 1u << 13,
    CU_PAD_MENU = 1u << 14,
    CU_PAD_OPTIONS = 1u << 15,
    CU_PAD_HOME = 1u << 16
};

typedef struct CUGamepadState {
    uintptr_t device;            // Opaque controller identity; 0 = none.
    uint32_t buttons;            // CU_PAD_* (pressed state).
    float left_x, left_y;        // -1..1, +y up (GameController convention).
    float right_x, right_y;
    float left_trigger, right_trigger; // 0..1.
} CUGamepadState;

// Pure policy: a gamepad, or a keyboard together with a mouse, can
// replace the touch overlay.
CU_EXPORT bool cu_input_hardware_covers_touch(uint32_t kinds);

// ---- Shared monitor, C API ----
// Device presence is cached on the main thread and safe to read anywhere.
CU_EXPORT uint32_t CUInputPresentDevices(void);
CU_EXPORT bool CUInputHardwarePresent(void);
CU_EXPORT bool CUInputHardwareCoversTouch(void);
// Mouse handlers attach only while active (for example, while game input is active). true.
CU_EXPORT void CUInputSetActive(bool active);
// Raw GCMouse motion accumulated since the last take (+y up). Any thread.
CU_EXPORT bool CUInputMouseTakeDelta(float *CU_INPUT_NULLABLE dx, float *CU_INPUT_NULLABLE dy);
CU_EXPORT uint32_t CUInputMouseButtons(void);
// Vertical / both scroll axes accumulated since the last take. Any thread.
CU_EXPORT float CUInputTakeScroll(void);
CU_EXPORT bool CUInputTakeScroll2(float *CU_INPUT_NULLABLE x, float *CU_INPUT_NULLABLE y);
// Main thread: current extended gamepad snapshot; false (zeroed) without one.
CU_EXPORT bool CUInputReadGamepad(CUGamepadState *CU_INPUT_NULLABLE state);
CU_EXPORT CUInputKind CUInputLastKind(void);
CU_EXPORT void CUInputNoteKind(CUInputKind kind);
// Called on the main thread after each device change with the present kinds.
typedef void (*CUInputDevicesChangedFunction)(uint32_t kinds, void *CU_INPUT_NULLABLE context);
CU_EXPORT void CUInputSetDevicesChangedCallback(CUInputDevicesChangedFunction CU_INPUT_NULLABLE function,
                                                void *CU_INPUT_NULLABLE context);
// Pointer lock through CUPointerLock.shared (no-op without one). Main thread.
CU_EXPORT void CUPointerLockSetWanted(bool wanted);
CU_EXPORT bool CUPointerLockIsLocked(void);

CU_INPUT_ASSUME_NONNULL_END
CU_EXTERN_C_END

#ifdef __OBJC__
#import <Foundation/Foundation.h>

@class GCController, GCExtendedGamepad, GCKeyboard, GCMouse, UIViewController;

NS_ASSUME_NONNULL_BEGIN

// Posted on the main thread after the monitor refreshed. userInfo carries
// CUInputDevicesReasonKey: the GameController notification name.
extern NSNotificationName const CUInputDevicesDidChangeNotification;
extern NSString *const CUInputDevicesReasonKey;

// Status line strings. Keys are the English defaults, looked up in `table`
// of `bundle` (so an app's Localizable.strings may translate them).
@interface CUInputStatusStrings : NSObject
@property(nonatomic, copy) NSString *keyboardConnected;     // "Keyboard connected"
@property(nonatomic, copy) NSString *keyboardDisconnected;  // "Keyboard disconnected"
@property(nonatomic, copy) NSString *mouseConnected;        // "Mouse connected"
@property(nonatomic, copy) NSString *mouseDisconnected;     // "Mouse disconnected"
@property(nonatomic, copy) NSString *controllerConnected;   // "Controller connected" (no vendor name)
@property(nonatomic, copy) NSString *controllerDisconnected;// "Controller disconnected"
@property(nonatomic, copy) NSString *separator;             // "  ·  "
@property(nonatomic) BOOL showsControllerVendorName;        // YES.
+ (instancetype)englishStrings;
+ (instancetype)stringsFromTable:(nullable NSString *)table bundle:(nullable NSBundle *)bundle;
@end

// Main thread only (except where the C API says otherwise).
@interface CUInputDevices : NSObject
@property(class, nonatomic, readonly) CUInputDevices *shared;

// Mouse handlers are attached only while active. Inactive clears the mouse
// state. YES.
@property(nonatomic) BOOL active;
// GCController.current.extendedGamepad, else the first extended gamepad.
@property(nonatomic, readonly, nullable) GCExtendedGamepad *gamepad;
@property(nonatomic, readonly, nullable) GCKeyboard *keyboard; // Coalesced keyboard.
// Every connected mouse is listened to while active. One physical mouse can
// appear as several GCMouse devices, and GCMouse.current moves between them
// as motion and buttons arrive; motion and scroll from all of them add up,
// and a button is held while any of them holds it.
@property(nonatomic, readonly) NSArray<GCMouse *> *mice; // Empty while inactive.
// The mouse to report, for example in a status line: GCMouse.current, else
// the previous one while connected, else the first. nil while inactive.
// Input comes from every mouse in `mice`, not only this one.
@property(nonatomic, readonly, nullable) GCMouse *mouse;
@property(nonatomic, readonly) uint32_t presentKinds; // CU_INPUT_*, regardless of `active`.
@property(nonatomic, readonly) BOOL hardwarePresent;
@property(nonatomic, readonly) BOOL hardwareCoversTouch;
// Default overlay policy: hide touch controls when a gamepad is present and
// the last input was not a finger, or when keyboard and mouse are present.
@property(nonatomic, readonly) BOOL prefersHiddenTouchOverlay;

@property(nonatomic) CUInputKind lastInputKind; // Mouse activity sets KEYBOARD_MOUSE.
@property(nonatomic, copy, nullable) void (^lastInputKindChanged)(CUInputKind kind);

// Called after each refresh triggered by a GameController notification.
@property(nonatomic, copy, nullable) void (^devicesChanged)(CUInputDevices *devices, NSNotificationName reason);
// Called when `mouse` changes. Held buttons and accumulated motion survive the
// change; buttons a disconnected mouse alone held are released first.
@property(nonatomic, copy, nullable) void (^mouseChanged)(GCMouse *_Nullable mouse);
// Raw callbacks on the main queue, in addition to accumulation.
@property(nonatomic, copy, nullable) void (^mouseMoved)(float dx, float dy); // +y up.
@property(nonatomic, copy, nullable) void (^mouseButtonChanged)(unsigned index, BOOL pressed);
@property(nonatomic, copy, nullable) void (^mouseScrolled)(float x, float y);

- (void)refresh;
- (void)noteInputKind:(CUInputKind)kind;

// Accumulators (thread-safe).
- (BOOL)takeMouseDeltaX:(float *_Nullable)dx y:(float *_Nullable)dy;
- (BOOL)takeScrollX:(float *_Nullable)x y:(float *_Nullable)y;
@property(nonatomic, readonly) uint32_t mouseButtons;
// YES once any mouse delivered raw motion since the last -resetMouseState
// (lock the pointer only after this: see CUPointerLock).
@property(nonatomic, readonly) BOOL mouseDeliveredRawMotion;
- (void)resetMouseState;
// A release can be lost around a pointer-lock transition: release any held
// button that no mouse still reports pressed (fires mouseButtonChanged).
- (void)reconcileMouseButtons;

- (NSString *)statusStringWithStrings:(nullable CUInputStatusStrings *)strings;
// The same line without creating the shared monitor, whose mouse handlers
// would replace an app's own GCMouse handlers (launchers, settings screens).
+ (NSString *)statusStringWithStrings:(nullable CUInputStatusStrings *)strings;
- (BOOL)readGamepad:(CUGamepadState *_Nullable)state;
@end

// What a view controller needs for pointer lock. The controller overrides
// -prefersPointerLocked to return lock.prefersPointerLocked.
@interface CUPointerLock : NSObject
@property(class, nonatomic, strong, nullable) CUPointerLock *shared; // For the C API.
- (instancetype)initWithViewController:(UIViewController *)viewController NS_DESIGNATED_INITIALIZER;
- (instancetype)init NS_UNAVAILABLE;
@property(nonatomic, weak, readonly, nullable) UIViewController *viewController;
@property(nonatomic, readonly) BOOL prefersPointerLocked;
// Requests an update only when the wish changes. Pass, for example,
// capture && CUInputDevices.mouseDeliveredRawMotion: UIKit-only pointers stop
// sending hover under a system lock.
- (void)setWantsLock:(BOOL)wantsLock;
@property(nonatomic, readonly, getter=isLocked) BOOL locked; // Scene's pointerLockState.
@end

NS_ASSUME_NONNULL_END
#endif

#endif
