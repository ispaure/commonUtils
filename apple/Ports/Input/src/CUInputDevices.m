// Hardware input device monitor. See include/CUInputDevices.h.
#import "CUInputDevices.h"
#include "CUMouseSet.h"

#import <GameController/GameController.h>
#import <UIKit/UIKit.h>

#include <os/lock.h>
#include <stdatomic.h>

NSNotificationName const CUInputDevicesDidChangeNotification = @"CUInputDevicesDidChangeNotification";
NSString *const CUInputDevicesReasonKey = @"CUInputDevicesReason";

static _Atomic uint32_t presentDevices;
static _Atomic int lastKind;
static CUInputDevicesChangedFunction changedFunction;
static void *changedContext;

bool cu_input_hardware_covers_touch(uint32_t kinds) {
    return (kinds & CU_INPUT_GAMEPAD) || ((kinds & CU_INPUT_KEYBOARD) && (kinds & CU_INPUT_MOUSE));
}

static GCExtendedGamepad *CUCurrentGamepad(void) {
    GCExtendedGamepad *pad = GCController.current.extendedGamepad;
    if (!pad)
        for (GCController *controller in GCController.controllers)
            if ((pad = controller.extendedGamepad)) break;
    return pad;
}

static GCControllerButtonInput *CUMouseButton(GCMouseInput *input, unsigned index) {
    switch (index) {
        case 0: return input.leftButton;
        case 1: return input.rightButton;
        case 2: return input.middleButton;
        default: {
            NSArray<GCControllerButtonInput *> *buttons = input.auxiliaryButtons;
            return index - 3 < buttons.count ? buttons[index - 3] : nil;
        }
    }
}

@implementation CUInputStatusStrings

+ (instancetype)englishStrings {
    return [self stringsFromTable:nil bundle:nil];
}

+ (instancetype)stringsFromTable:(NSString *)table bundle:(NSBundle *)bundle {
    CUInputStatusStrings *strings = [self new];
    NSString *(^text)(NSString *) = ^NSString *(NSString *english) {
        return bundle ? [bundle localizedStringForKey:english value:english table:table] : english;
    };
    strings.keyboardConnected = text(@"Keyboard connected");
    strings.keyboardDisconnected = text(@"Keyboard disconnected");
    strings.mouseConnected = text(@"Mouse connected");
    strings.mouseDisconnected = text(@"Mouse disconnected");
    strings.controllerConnected = text(@"Controller connected");
    strings.controllerDisconnected = text(@"Controller disconnected");
    strings.separator = @"  ·  ";
    strings.showsControllerVendorName = YES;
    return strings;
}
@end

@implementation CUInputDevices {
    os_unfair_lock _lock;
    float _dx, _dy, _scrollX, _scrollY;
    BOOL _motion, _rawMotion;
    uint32_t _buttons;
    cu_mouse_set _mouseSet;  // Under _lock with _buttons.
    NSArray<GCMouse *> *_mice;
    GCMouse *_mouse;
}

+ (CUInputDevices *)shared {
    static CUInputDevices *shared;
    static dispatch_once_t once;
    dispatch_once(&once, ^{ shared = [CUInputDevices new]; });
    return shared;
}

- (instancetype)init {
    if ((self = [super init])) {
        _lock = OS_UNFAIR_LOCK_INIT;
        _active = YES;
        NSNotificationCenter *center = NSNotificationCenter.defaultCenter;
        for (NSNotificationName name in @[GCMouseDidConnectNotification, GCMouseDidDisconnectNotification,
                 GCMouseDidBecomeCurrentNotification, GCKeyboardDidConnectNotification,
                 GCKeyboardDidDisconnectNotification, GCControllerDidConnectNotification,
                 GCControllerDidDisconnectNotification, GCControllerDidBecomeCurrentNotification])
            [center addObserver:self selector:@selector(devicesChanged:) name:name object:nil];
        if (NSThread.isMainThread) [self refresh];
        else dispatch_async(dispatch_get_main_queue(), ^{ [self refresh]; });
    }
    return self;
}

- (void)dealloc {
    [NSNotificationCenter.defaultCenter removeObserver:self];
}

- (void)devicesChanged:(NSNotification *)notification {
    NSNotificationName reason = notification.name;
    dispatch_async(dispatch_get_main_queue(), ^{
        [self refresh];
        if (self.devicesChanged) self.devicesChanged(self, reason);
        if (changedFunction) changedFunction(self.presentKinds, changedContext);
        [NSNotificationCenter.defaultCenter postNotificationName:CUInputDevicesDidChangeNotification object:self
                                                        userInfo:@{CUInputDevicesReasonKey: reason}];
    });
}

- (GCExtendedGamepad *)gamepad { return CUCurrentGamepad(); }
- (GCKeyboard *)keyboard { return GCKeyboard.coalescedKeyboard; }
- (GCMouse *)mouse { return _mouse; }
- (NSArray<GCMouse *> *)mice { return _mice ?: @[]; }
- (uint32_t)presentKinds { return atomic_load(&presentDevices); }
- (BOOL)hardwarePresent { return self.presentKinds != 0; }
- (BOOL)hardwareCoversTouch { return cu_input_hardware_covers_touch(self.presentKinds); }

- (BOOL)prefersHiddenTouchOverlay {
    const uint32_t kinds = self.presentKinds;
    return ((kinds & CU_INPUT_GAMEPAD) && self.lastInputKind != CU_INPUT_KIND_FINGER) ||
           ((kinds & CU_INPUT_KEYBOARD) && (kinds & CU_INPUT_MOUSE));
}

- (CUInputKind)lastInputKind { return (CUInputKind)atomic_load(&lastKind); }

- (void)setLastInputKind:(CUInputKind)kind {
    if ((CUInputKind)atomic_exchange(&lastKind, (int)kind) == kind) return;
    if (self.lastInputKindChanged) self.lastInputKindChanged(kind);
}

- (void)noteInputKind:(CUInputKind)kind { self.lastInputKind = kind; }

- (void)setActive:(BOOL)active {
    if (_active == active) return;
    _active = active;
    [self refresh];
}

- (void)refresh {
    [self refreshMouse];
    const uint32_t kinds = (GCKeyboard.coalescedKeyboard ? CU_INPUT_KEYBOARD : 0u) |
        ((GCMouse.current || GCMouse.mice.count) ? CU_INPUT_MOUSE : 0u) |
        (CUCurrentGamepad() ? CU_INPUT_GAMEPAD : 0u);
    atomic_store(&presentDevices, kinds);
}

- (void)clearMouseLocked {
    _dx = _dy = _scrollX = _scrollY = 0;
    _motion = _rawMotion = NO;
    _buttons = 0;
    cu_mouse_set_reset(&_mouseSet);
}

- (void)resetMouseState {
    os_unfair_lock_lock(&_lock);
    [self clearMouseLocked];
    os_unfair_lock_unlock(&_lock);
}

- (void)detachMouse:(GCMouse *)mouse {
    GCMouseInput *input = mouse.mouseInput;
    input.mouseMovedHandler = nil;
    input.scroll.valueChangedHandler = nil;
    input.leftButton.pressedChangedHandler = nil;
    input.rightButton.pressedChangedHandler = nil;
    input.middleButton.pressedChangedHandler = nil;
    for (GCControllerButtonInput *button in input.auxiliaryButtons) button.pressedChangedHandler = nil;
}

// Listens to every connected mouse. One physical mouse can appear as several
// GCMouse devices, and GCMouse.current moves between them as motion and
// buttons arrive: following only the current one dropped a button held
// across a switch, so its release never arrived.
- (void)refreshMouse {
    NSArray<GCMouse *> *next = _active ? GCMouse.mice : @[];
    NSArray<GCMouse *> *previous = _mice ?: @[];
    if (![[NSSet setWithArray:next] isEqualToSet:[NSSet setWithArray:previous]]) {
        _mice = [next copy];
        for (GCMouse *mouse in previous) {
            if ([next containsObject:mouse]) continue;
            [self detachMouse:mouse];
            if (_active) [self releaseButtons:[self removeMouseLocked:mouse]];
        }
        if (!_active) [self resetMouseState];
        for (GCMouse *mouse in next)
            if (![previous containsObject:mouse]) [self attachMouse:mouse];
    }
    GCMouse *current = GCMouse.current;
    GCMouse *reported = [next containsObject:current] ? current : ([next containsObject:_mouse] ? _mouse : next.firstObject);
    if (_mouse == reported) return;
    _mouse = reported;
    if (self.mouseChanged) self.mouseChanged(reported);
}

- (unsigned)removeMouseLocked:(GCMouse *)mouse {
    os_unfair_lock_lock(&_lock);
    const unsigned released = cu_mouse_set_remove(&_mouseSet, (__bridge const void *)mouse);
    os_unfair_lock_unlock(&_lock);
    return released;
}

- (void)releaseButtons:(unsigned)released {
    for (unsigned i = 0; i < CU_MOUSE_MAX_BUTTONS; ++i)
        if (released & (1u << i)) [self mouseButton:i pressed:NO];
}

- (void)attachMouse:(GCMouse *)mouse {
    mouse.handlerQueue = dispatch_get_main_queue();
    GCMouseInput *input = mouse.mouseInput;
    __weak CUInputDevices *weakSelf = self;
    __weak GCMouse *weakMouse = mouse;
    BOOL (^listening)(CUInputDevices *) = ^BOOL(CUInputDevices *devices) {
        GCMouse *strongMouse = weakMouse;
        return devices && strongMouse && devices->_active && [devices->_mice containsObject:strongMouse];
    };
    input.mouseMovedHandler = ^(GCMouseInput *unused, float dx, float dy) {
        (void)unused;
        CUInputDevices *devices = weakSelf;
        if (!listening(devices) || (!dx && !dy)) return;
        os_unfair_lock_lock(&devices->_lock);
        devices->_dx += dx;
        devices->_dy += dy;
        devices->_motion = devices->_rawMotion = YES;
        os_unfair_lock_unlock(&devices->_lock);
        devices.lastInputKind = CU_INPUT_KIND_KEYBOARD_MOUSE;
        if (devices.mouseMoved) devices.mouseMoved(dx, dy);
    };
    input.scroll.valueChangedHandler = ^(GCControllerDirectionPad *scroll, float x, float y) {
        (void)scroll;
        CUInputDevices *devices = weakSelf;
        if (!listening(devices)) return;
        os_unfair_lock_lock(&devices->_lock);
        devices->_scrollX += x;
        devices->_scrollY += y;
        os_unfair_lock_unlock(&devices->_lock);
        if (devices.mouseScrolled) devices.mouseScrolled(x, y);
    };
    const unsigned count = MIN(CU_MOUSE_MAX_BUTTONS, 3u + (unsigned)input.auxiliaryButtons.count);
    for (unsigned i = 0; i < count; ++i) {
        GCControllerButtonInput *button = CUMouseButton(input, i);
        // A button held as the mouse arrives was pressed before this handler existed.
        if (button.isPressed) [self mouse:mouse button:i pressed:YES];
        button.pressedChangedHandler = ^(GCControllerButtonInput *unusedButton, float value, BOOL pressed) {
            (void)unusedButton;
            (void)value;
            CUInputDevices *devices = weakSelf;
            GCMouse *strongMouse = weakMouse;
            if (!listening(devices)) return;
            [devices mouse:strongMouse button:i pressed:pressed];
        };
    }
}

// One mouse's button edge: reported once the merged state changes.
- (void)mouse:(GCMouse *)mouse button:(unsigned)index pressed:(BOOL)pressed {
    os_unfair_lock_lock(&_lock);
    const unsigned changed = cu_mouse_set_button(&_mouseSet, (__bridge const void *)mouse, index, pressed);
    os_unfair_lock_unlock(&_lock);
    if (changed) [self mouseButton:index pressed:pressed];
    else if (pressed) self.lastInputKind = CU_INPUT_KIND_KEYBOARD_MOUSE;
}

- (void)mouseButton:(unsigned)index pressed:(BOOL)pressed {
    const uint32_t bit = 1u << index;
    os_unfair_lock_lock(&_lock);
    const BOOL changed = !!(_buttons & bit) != !!pressed;
    if (pressed) _buttons |= bit;
    else _buttons &= ~bit;
    os_unfair_lock_unlock(&_lock);
    if (pressed) self.lastInputKind = CU_INPUT_KIND_KEYBOARD_MOUSE;
    if (changed && self.mouseButtonChanged) self.mouseButtonChanged(index, pressed);
}

- (void)reconcileMouseButtons {
    if (!self.mouseButtons) return;
    for (GCMouse *mouse in _mice) {
        os_unfair_lock_lock(&_lock);
        const unsigned held = cu_mouse_set_device_held(&_mouseSet, (__bridge const void *)mouse);
        os_unfair_lock_unlock(&_lock);
        GCMouseInput *input = mouse.mouseInput;
        for (unsigned i = 0; i < CU_MOUSE_MAX_BUTTONS; ++i)
            if ((held & (1u << i)) && !CUMouseButton(input, i).isPressed) [self mouse:mouse button:i pressed:NO];
    }
}

- (BOOL)takeMouseDeltaX:(float *)dx y:(float *)dy {
    os_unfair_lock_lock(&_lock);
    const float x = _dx, y = _dy;
    const BOOL moved = _motion;
    _dx = _dy = 0;
    _motion = NO;
    os_unfair_lock_unlock(&_lock);
    if (dx) *dx = x;
    if (dy) *dy = y;
    return moved && (x || y);
}

- (BOOL)takeScrollX:(float *)x y:(float *)y {
    os_unfair_lock_lock(&_lock);
    const float sx = _scrollX, sy = _scrollY;
    _scrollX = _scrollY = 0;
    os_unfair_lock_unlock(&_lock);
    if (x) *x = sx;
    if (y) *y = sy;
    return sx || sy;
}

- (uint32_t)mouseButtons {
    os_unfair_lock_lock(&_lock);
    const uint32_t buttons = _buttons;
    os_unfair_lock_unlock(&_lock);
    return buttons;
}

- (BOOL)mouseDeliveredRawMotion {
    os_unfair_lock_lock(&_lock);
    const BOOL seen = _rawMotion;
    os_unfair_lock_unlock(&_lock);
    return seen;
}

- (NSString *)statusStringWithStrings:(CUInputStatusStrings *)strings {
    return [CUInputDevices statusStringWithStrings:strings];
}

+ (NSString *)statusStringWithStrings:(CUInputStatusStrings *)strings {
    if (!strings) strings = [CUInputStatusStrings englishStrings];
    GCExtendedGamepad *pad = CUCurrentGamepad();
    NSString *controller = pad ? ((strings.showsControllerVendorName ? pad.controller.vendorName : nil) ?:
                                  strings.controllerConnected)
                               : strings.controllerDisconnected;
    NSArray<NSString *> *devices = @[
        GCKeyboard.coalescedKeyboard ? strings.keyboardConnected : strings.keyboardDisconnected,
        (GCMouse.current || GCMouse.mice.count) ? strings.mouseConnected : strings.mouseDisconnected,
        controller
    ];
    return [devices componentsJoinedByString:strings.separator];
}

- (BOOL)readGamepad:(CUGamepadState *)state {
    if (!state) return NO;
    memset(state, 0, sizeof *state);
    GCExtendedGamepad *pad = CUCurrentGamepad();
    if (!pad) return NO;
    state->device = (uintptr_t)(__bridge void *)pad.controller;
    state->left_x = pad.leftThumbstick.xAxis.value;
    state->left_y = pad.leftThumbstick.yAxis.value;
    state->right_x = pad.rightThumbstick.xAxis.value;
    state->right_y = pad.rightThumbstick.yAxis.value;
    state->left_trigger = pad.leftTrigger.value;
    state->right_trigger = pad.rightTrigger.value;
    GCControllerButtonInput *buttons[] = {pad.buttonA, pad.buttonB, pad.buttonX, pad.buttonY, pad.dpad.up,
        pad.dpad.down, pad.dpad.left, pad.dpad.right, pad.leftShoulder, pad.rightShoulder, pad.leftTrigger,
        pad.rightTrigger, pad.leftThumbstickButton, pad.rightThumbstickButton, pad.buttonMenu, pad.buttonOptions,
        pad.buttonHome};
    for (unsigned i = 0; i < sizeof buttons / sizeof *buttons; ++i)
        if (buttons[i].isPressed) state->buttons |= 1u << i;
    return YES;
}
@end

static CUPointerLock *sharedPointerLock;

@implementation CUPointerLock

+ (CUPointerLock *)shared { return sharedPointerLock; }
+ (void)setShared:(CUPointerLock *)shared { sharedPointerLock = shared; }

- (instancetype)initWithViewController:(UIViewController *)viewController {
    if ((self = [super init])) _viewController = viewController;
    return self;
}

- (void)setWantsLock:(BOOL)wantsLock {
    if (_prefersPointerLocked == wantsLock) return;
    _prefersPointerLocked = wantsLock;
    [self.viewController setNeedsUpdateOfPrefersPointerLocked];
}

- (BOOL)isLocked {
    return self.viewController.viewIfLoaded.window.windowScene.pointerLockState.isLocked;
}
@end

uint32_t CUInputPresentDevices(void) {
    (void)CUInputDevices.shared;
    return atomic_load(&presentDevices);
}

bool CUInputHardwarePresent(void) { return CUInputPresentDevices() != 0; }
bool CUInputHardwareCoversTouch(void) { return cu_input_hardware_covers_touch(CUInputPresentDevices()); }

void CUInputSetActive(bool active) {
    if (NSThread.isMainThread) CUInputDevices.shared.active = active;
    else dispatch_async(dispatch_get_main_queue(), ^{ CUInputDevices.shared.active = active; });
}

bool CUInputMouseTakeDelta(float *dx, float *dy) { return [CUInputDevices.shared takeMouseDeltaX:dx y:dy]; }
uint32_t CUInputMouseButtons(void) { return CUInputDevices.shared.mouseButtons; }

float CUInputTakeScroll(void) {
    float y = 0;
    [CUInputDevices.shared takeScrollX:NULL y:&y];
    return y;
}

bool CUInputTakeScroll2(float *x, float *y) { return [CUInputDevices.shared takeScrollX:x y:y]; }
bool CUInputReadGamepad(CUGamepadState *state) { return [CUInputDevices.shared readGamepad:state]; }
CUInputKind CUInputLastKind(void) { return (CUInputKind)atomic_load(&lastKind); }

void CUInputNoteKind(CUInputKind kind) {
    if (NSThread.isMainThread) [CUInputDevices.shared noteInputKind:kind];
    else dispatch_async(dispatch_get_main_queue(), ^{ [CUInputDevices.shared noteInputKind:kind]; });
}

void CUInputSetDevicesChangedCallback(CUInputDevicesChangedFunction function, void *context) {
    changedFunction = function;
    changedContext = context;
    (void)CUInputDevices.shared;
}

void CUPointerLockSetWanted(bool wanted) { [sharedPointerLock setWantsLock:wanted]; }
bool CUPointerLockIsLocked(void) { return sharedPointerLock.locked; }
