// Menu navigation sampler and keyboard helper. See include/CUMenuNavigation.h.
// Generalizes NOLF2's NOLFLauncher -sampleNavigation and -pressesBegan:.
#import "CUMenuNavigation.h"

#import <GameController/GameController.h>
#import <QuartzCore/QuartzCore.h>
#import <UIKit/UIKit.h>

@implementation CUMenuNavigation {
    cu_menu_nav_state _state;
    CADisplayLink *_link;
    GCExtendedGamepad *_gamepad; // Strong: identity must not be reused while compared.
}

- (instancetype)init {
    if ((self = [super init])) {
        cu_menu_nav_config_default(&_configuration);
        cu_menu_nav_reset(&_state);
    }
    return self;
}

- (void)dealloc {
    [_link invalidate];
}

+ (GCExtendedGamepad *)currentGamepad {
    GCExtendedGamepad *pad = GCController.current.extendedGamepad;
    if (!pad)
        for (GCController *controller in GCController.controllers)
            if ((pad = controller.extendedGamepad)) break;
    return pad;
}

+ (uint32_t)buttonsForGamepad:(GCExtendedGamepad *)pad {
    if (!pad) return 0;
    uint32_t buttons = 0;
    if (pad.buttonA.pressed) buttons |= CU_MENU_ACTIVATE;
    if (pad.buttonB.pressed) buttons |= CU_MENU_BACK;
    if (pad.dpad.up.pressed) buttons |= CU_MENU_UP;
    if (pad.dpad.down.pressed) buttons |= CU_MENU_DOWN;
    if (pad.dpad.left.pressed) buttons |= CU_MENU_LEFT;
    if (pad.dpad.right.pressed) buttons |= CU_MENU_RIGHT;
    if (pad.leftShoulder.pressed) buttons |= CU_MENU_PREVIOUS;
    if (pad.rightShoulder.pressed) buttons |= CU_MENU_NEXT;
    if (pad.leftTrigger.pressed) buttons |= CU_MENU_PAGE_PREVIOUS;
    if (pad.rightTrigger.pressed) buttons |= CU_MENU_PAGE_NEXT;
    if (pad.buttonX.pressed) buttons |= CU_MENU_ALTERNATE;
    if (pad.buttonY.pressed) buttons |= CU_MENU_DETAIL;
    if (pad.buttonMenu.pressed) buttons |= CU_MENU_MENU;
    if (pad.buttonOptions.pressed) buttons |= CU_MENU_OPTIONS;
    return buttons;
}

- (GCExtendedGamepad *)gamepad { return _gamepad; }
- (uint32_t)held { return _state.held; }
- (BOOL)running { return _link != nil; }

- (uint32_t)sampleGamepad:(GCExtendedGamepad *)pad {
    const uint32_t buttons = [CUMenuNavigation buttonsForGamepad:pad];
    const uint32_t held = pad ? cu_menu_nav_held(&_configuration, buttons, pad.leftThumbstick.xAxis.value,
                                                 pad.leftThumbstick.yAxis.value)
                              : 0;
    bool changed = false;
    const uint32_t pressed = cu_menu_nav_step(&_state, &_configuration, (uintptr_t)(__bridge void *)pad, held,
                                              CACurrentMediaTime(), &changed);
    _gamepad = pad;
    if (self.shouldDispatch && !self.shouldDispatch()) return pressed;
    if (changed && self.deviceChanged) self.deviceChanged(pad);
    const uint32_t event = cu_menu_nav_first(pressed);
    if (event && self.handler) self.handler(event);
    return pressed;
}

- (uint32_t)sampleCurrentGamepad {
    return [self sampleGamepad:[CUMenuNavigation currentGamepad]];
}

- (void)displayLinkFired:(CADisplayLink *)link {
    (void)link;
    if (self.tick) self.tick(self);
    [self sampleCurrentGamepad];
}

- (void)startWithPreferredFramesPerSecond:(NSInteger)framesPerSecond {
    if (_link) return;
    // The display link retains its target; -stop breaks the cycle.
    _link = [CADisplayLink displayLinkWithTarget:self selector:@selector(displayLinkFired:)];
    _link.preferredFramesPerSecond = framesPerSecond;
    [_link addToRunLoop:NSRunLoop.mainRunLoop forMode:NSRunLoopCommonModes];
}

- (void)stop {
    [_link invalidate];
    _link = nil;
    [self reset];
}

- (void)reset {
    cu_menu_nav_reset(&_state);
    _gamepad = nil;
}
@end

@implementation CUMenuKeyboard {
    NSMutableSet<NSNumber *> *_held;
}

- (instancetype)init {
    if ((self = [super init])) {
        _held = [NSMutableSet set];
        NSMutableDictionary<NSNumber *, NSNumber *> *map = [NSMutableDictionary dictionary];
        for (NSNumber *usage in @[@(UIKeyboardHIDUsageKeyboardUpArrow), @(UIKeyboardHIDUsageKeyboardDownArrow),
                 @(UIKeyboardHIDUsageKeyboardLeftArrow), @(UIKeyboardHIDUsageKeyboardRightArrow),
                 @(UIKeyboardHIDUsageKeyboardReturnOrEnter), @(UIKeyboardHIDUsageKeypadEnter),
                 @(UIKeyboardHIDUsageKeyboardEscape)])
            map[usage] = @(cu_menu_key_event(usage.longValue));
        _keyMap = map;
    }
    return self;
}

- (NSSet<UIPress *> *)pressesBegan:(NSSet<UIPress *> *)presses handler:(void (^)(CUMenuEvent))handler {
    NSMutableSet<UIPress *> *unhandled = [presses mutableCopy];
    for (UIPress *press in presses) {
        if (!press.key) continue;
        NSNumber *code = @(press.key.keyCode);
        NSNumber *event = self.keyMap[code];
        if (!event.unsignedIntValue) continue;
        if (![_held containsObject:code] && handler) handler(event.unsignedIntValue);
        [unhandled removeObject:press];
        [_held addObject:code];
    }
    return unhandled;
}

- (void)pressesEnded:(NSSet<UIPress *> *)presses {
    for (UIPress *press in presses)
        if (press.key) [_held removeObject:@(press.key.keyCode)];
}

- (void)pressesCancelled {
    [_held removeAllObjects];
}
@end
