# Input

For developers of iOS game ports who build with CMake or plain clang. After reading this
you can add hardware controller, keyboard and mouse input, controller and touch haptics,
gyro aim, per-controller bindings and controller/keyboard menu navigation to a port by
compiling a few sources,
without copying another port's code, and keep an existing port's behaviour and stored
settings unchanged.

The module holds only code written for the ports (none from the upstream engines).
Game-specific parts stay in each port: drawing the touch overlay, action names, engine
key codes, decision/quick-action routing and option validation. Where the touch controls
go is written in the shared layout format (`CUTouchLayout.h`), so every port describes
its layouts the same way.

## Layout and naming

| Path | Contents |
| --- | --- |
| `include/` | Public headers. `CUInput.h` includes them all; `CUInputBase.h` adds Objective-C-only nullability helpers to `CUPortsBase.h`. |
| `src/*.c` | Pure C cores, no Apple framework, host-testable. |
| `src/*.m` | Objective-C (ARC) services on GameController, Core Haptics, Core Motion and UIKit. |
| `tests/` | `run_tests.sh` (macOS host tests), `check_compile.sh` (iOS device and simulator). |

Every header compiles from C, C++, Objective-C and Objective-C++. Objective-C
declarations sit behind `__OBJC__`.

Naming:

- `cu_snake_case` is a pure C core: deterministic, no global state, safe on any thread.
- `CUCamelCase()` is a C function backed by an Objective-C service, usually a shared
  instance. Each header says which thread it may be called from.
- `CUClassName` is the Objective-C class behind those functions.

## Adoption

1. Add the sources. The pure C files are the platform-neutral core in
   [`ports/Input`](../../../ports/Ports.md) (shared with Android); use them on their own,
   or add the Objective-C service you need together with them:

   | You need | Compile |
   | --- | --- |
   | Stick, pointer and mouse-axis math | `ports/Input/src/cu_input_math.c` |
   | Gyro aim | `ports/Input/src/cu_gyro.c`, `src/CUGyroLook.m` |
   | Menu navigation | `ports/Input/src/cu_menu_nav.c`, `src/CUMenuNavigation.m` |
   | Device monitor, pointer lock, gamepad snapshot | `src/CUInputDevices.m` |
   | Controller haptics | `src/CUControllerHaptics.m` |
   | Touch haptics | `src/CUTouchHaptics.m` |
   | Per-controller bindings | `src/CUControllerBindings.m` |
   | Touch-control layouts | `ports/Input/src/cu_touch_layout.c` |

2. Add the include directories `ports/Common/include`, `ports/Input/include` and
   `apple/Ports/Input/include`.
3. Compile the `.m` files with `-fobjc-arc`. They need no C++.
4. Link `GameController`, `CoreHaptics`, `CoreMotion`, `UIKit`, `QuartzCore` and `Foundation`.
5. Info.plist: no key is required. Core Motion rotation rates need no permission.
   `NSMotionUsageDescription` is needed only if you set
   `CUGyroLook.requiresMotionUsageDescription = YES` (a defensive rule). If you do,
   and the key is missing, gyro aim stays unavailable.
   Add `GCSupportsControllerUserInteraction` and `GCSupportedGameControllers` as your
   port already does for controllers.
6. Minimum deployment target: iOS 16. iOS 27 APIs compile only with the iOS 27 SDK
   (`CU_HAS_IOS27_SDK`) and run behind `@available`. With an older Xcode or an older
   OS, the module takes its fallback path.

CMake sketch:

```cmake
set(CU_CORE ${COMMON_UTILS}/ports)
set(CU_PORTS ${COMMON_UTILS}/apple/Ports)
target_sources(game PRIVATE
    ${CU_CORE}/Input/src/cu_input_math.c ${CU_CORE}/Input/src/cu_gyro.c
    ${CU_PORTS}/Input/src/CUGyroLook.m ${CU_PORTS}/Input/src/CUInputDevices.m)
target_include_directories(game PRIVATE ${CU_CORE}/Common/include ${CU_CORE}/Input/include
    ${CU_PORTS}/Input/include)
set_source_files_properties(${CU_PORTS}/Input/src/CUGyroLook.m ${CU_PORTS}/Input/src/CUInputDevices.m
    PROPERTIES COMPILE_FLAGS "-fobjc-arc")
target_link_libraries(game PRIVATE "-framework GameController" "-framework CoreMotion" "-framework UIKit")
```

## API reference

### CUInputMath.h (pure C)

- Stick math. Axes follow GameController: +y is up. Direction bits are `CU_DIR_LEFT 1`,
  `RIGHT 2`, `UP 4`, `DOWN 8`.
  - `cu_stick_directions(x, y, dead_zone, CU_STICK_DIAGONAL_RATIO /*.38*/)`: eight headings.
  - `cu_stick_axis_directions(x, y, CU_STICK_MENU_AXIS_THRESHOLD /*.32*/)`: thresholds per axis.
  - `cu_stick_runs(x, y, was, CU_STICK_RUN_ON /*.65*/, CU_STICK_RUN_OFF /*.55*/)`: run
    detection with hysteresis.
  - `cu_stick_radial(x, y, dead, &ox, &oy)`: a radial dead zone that rescales the rest of
    the travel to 0..1.
  - `cu_stick_look(x, y, dead, speed, CU_STICK_LOOK_RATE_X /*700*/, CU_STICK_LOOK_RATE_Y /*520*/, elapsed, &dx, &dy)`:
    right-stick look in screen axes.
- `cu_pointer_buttons`: begin, end, use_raw and reset. UIKit indirect-pointer touches
  become button edges, and buttons that deliver raw GCMouse edges are ignored.
- `cu_handheld_mouse_axes(foldable, split, division_empty, portrait, upside_down)` and
  `cu_mouse_raw_delta(x, y, axes, &ox, &oy)`: correct raw GCMouse deltas (+y up) for
  screen axes, including a foldable's folded portrait display with an external screen.
- `cu_clampf`.


### CUMouseSet.h (pure C, header only)

- `cu_mouse_set` merges button edges from several mice, keyed by an opaque device
  pointer (a GCMouse): `cu_mouse_set_button(set, device, index, pressed)` returns the
  button's bit when the merged state changed, `cu_mouse_set_remove(set, device)` the
  buttons released when a device goes away, and `cu_mouse_set_held` and
  `cu_mouse_set_device_held` the merged and per-device state. `CUInputDevices` uses it;
  use it directly in a view that attaches its own GCMouse handlers, with one handler set
  per mouse in `GCMouse.mice`.
### CUInputDevices.h

- `CUInputDevices.shared` observes the connect, disconnect and become-current
  notifications for GCMouse, GCKeyboard and GCController. Each notification triggers a
  refresh on the main queue, which:
  - calls `devicesChanged(devices, reason)`,
  - posts `CUInputDevicesDidChangeNotification` (`userInfo[CUInputDevicesReasonKey]` is
    the GameController notification name),
  - calls the C callback set with `CUInputSetDevicesChangedCallback`.
- Device properties:
  - `gamepad` is `GCController.current.extendedGamepad`, else the first extended gamepad.
  - `keyboard` is the coalesced keyboard.
  - `mice` lists every connected mouse; all of them are listened to while `active`
    (default YES). One physical mouse can appear as several GCMouse devices, and
    `GCMouse.current` moves between them as motion and buttons arrive.
  - `mouse` is the one to report: `GCMouse.current`, else the previous mouse while it is
    still connected, else the first mouse.
- `presentKinds` reports `CU_INPUT_KEYBOARD 1 | CU_INPUT_MOUSE 2 | CU_INPUT_GAMEPAD 4`
  (stable bits, safe to record). `hardwarePresent` is true when any is present.
- Overlay policy:
  - `hardwareCoversTouch` is true for a gamepad, or for a keyboard with a mouse.
  - `prefersHiddenTouchOverlay` is true for a gamepad when the last input was not a
    finger, or for a keyboard with a mouse.
  - `lastInputKind` is unknown, finger, controller or keyboard-mouse. Mouse activity sets
    it. Call `noteInputKind:` for touches, gamepad changes and key presses.
- Mouse:
  - The `mouseMoved`, `mouseButtonChanged` and `mouseScrolled` blocks run on the main
    queue.
  - Thread-safe accumulators: `takeMouseDeltaX:y:` (raw axes, +y up),
    `takeScrollX:y:` and `mouseButtons`. Bits 0, 1 and 2 are left, right and middle;
    bits 3 and up are auxiliary buttons.
  - Motion and scroll from every mouse add up. A button is held while any mouse holds
    it ([CUMouseSet.h](../../../ports/Input/include/CUMouseSet.h)), so a switch of
    `GCMouse.current` mid-click keeps both the press and the release.
  - `mouseDeliveredRawMotion` stays true until the next `resetMouseState`.
  - `reconcileMouseButtons` releases buttons that no mouse still reports pressed.
  - `mouseChanged` runs when `mouse` changes. Held buttons survive it; buttons only a
    disconnected mouse held are released.
- `statusStringWithStrings:` builds the device status line, for example
  "Keyboard connected  ·  Mouse disconnected  ·  DualSense Wireless Controller".
  The class method `+statusStringWithStrings:` builds it without creating the shared
  monitor: use it in screens of an app that attaches its own GCMouse handlers, which
  the monitor would replace (the LaunchMenu status line does).
  `CUInputStatusStrings stringsFromTable:bundle:` localizes it. Its keys are the English
  texts, and `separator` and `showsControllerVendorName` can be changed.
- `readGamepad:` and `CUInputReadGamepad(&state)` take a `CUGamepadState` snapshot:
  `CU_PAD_*` buttons, sticks, triggers and an opaque device id. Call them on the main
  thread.
- `CUPointerLock`: the view controller returns `lock.prefersPointerLocked` from
  `-prefersPointerLocked`. `setWantsLock:` calls `setNeedsUpdateOfPrefersPointerLocked`
  only when the request changes, and `locked` reads the scene's `pointerLockState`.
  Engines can use `CUPointerLock.shared` through `CUPointerLockSetWanted` and
  `CUPointerLockIsLocked`.
- C API: `CUInputPresentDevices`, `CUInputHardwarePresent` and
  `CUInputHardwareCoversTouch` work on any thread. `CUInputMouseTakeDelta`,
  `CUInputMouseButtons`, `CUInputTakeScroll` and `CUInputTakeScroll2` also work on any
  thread. The others are `CUInputSetActive`, `CUInputReadGamepad`, `CUInputLastKind`
  and `CUInputNoteKind`.
- `cu_input_hardware_covers_touch(kinds)` is the pure overlay policy.

### CUControllerHaptics.h

- Event pulses:
  - `registerPulse:forEvent:` registers a `CUHapticPulse`: a transient with intensity
    and sharpness, plus an optional continuous tail at `intensity * .42`, sharpness .12.
    `CUHapticPulseMake(i, s, tail)` builds one.
  - `playEvent:` plays it. Players are cached per event.
  - `playPulse:` plays an ad-hoc pulse.
  - A pulse requested while the engine is starting plays only if the engine starts
    within `pendingReplayWindow` (.12 s).
- Continuous rumble:
  - `setContinuousLevel:` takes 0..1 per frame and drives a looping 30 s continuous
    event (sharpness `continuousSharpness` .25) through the intensity control. 0 stops it.
  - `setContinuousLow:high:` drives the left and right handle motors when the controller
    has them (`supportsDualMotors`), with sharpness .1 and .6. Otherwise the default
    motor takes `max(low, high)`.
- Lifecycle:
  - `useController:` re-targets and releases the old engine. With
    `startsEngineEagerly` (YES) the engine starts right away.
  - `followsCurrentController` (NO) re-targets to `GCController.current`, else the first
    controller, before every request.
  - Stop and reset handlers drop the players, and the next request restarts the engine.
    A failed start retries after `retryDelay` (1 s).
  - `stop` releases the engines. `enabled = NO` does too and ignores requests.
    `enabledDefaultsKey` with `enabledDefaultValue` binds `enabled` to a boolean
    NSUserDefaults key and observes changes.
  - `log` is an optional diagnostics block.
- C API (any thread; calls are dispatched to main): `CUControllerHapticsSetEnabled`,
  `CUControllerHapticsBindDefaultsKey`, `CUControllerHapticsSetFollowsCurrentController`,
  `CUControllerHapticsUseCurrentController` and `CUControllerHapticsUseNoController`.
  Also `CUControllerHapticsRegisterPulse`, `CUControllerHapticsPlay`,
  `CUControllerHapticsPulse(intensity, sharpness, tail_seconds)`,
  `CUControllerHapticsSetLevel`, `CUControllerHapticsSetLevels` and
  `CUControllerHapticsStop`.

### CUTouchHaptics.h

- `CUTouchHaptics.shared` holds prepared impact generators (light, medium, heavy, soft and
  rigid), a selection generator and a notification generator.
- Modern path (iOS 17.5 and later): with `view` set and `prefersViewAttachedGenerators`
  (YES), the generators are created for that view. Otherwise the module uses the classic
  initializers.
- C API (any thread): `CUTouchHapticsSetEnabled`, `CUTouchHapticsPrepare`,
  `CUTouchHapticsImpact(style, intensity)` (an intensity below 0 plays the default),
  `CUTouchHapticsSelection` and `CUTouchHapticsNotify`.

### CUGyroLook.h

The pure C core:

- `cu_gyro_look_rates(config, rate[3], gravity|NULL, frame, elapsed, sensitivity, &look)`
  is stateless.
- `cu_gyro_step(&state, config, &sample, frame, sensitivity, now, &look)` is stateful. It
  keeps the clock and the optional bias calibration.
- `cu_gyro_reset(&state, now)` and `cu_gyro_reset_timing(&state)` reset it.
- `cu_gyro_frame_for_interface_orientation(UIInterfaceOrientation)` maps an orientation
  to a frame.
- Output: `look.dx` and `look.dy` in screen axes (+x right, +y down), plus `yaw_rate`,
  `pitch_rate` and `seconds`.

| `cu_gyro_config` field | Default | Meaning |
| --- | --- | --- |
| `counts_per_radian` | 180 | Output units per radian at sensitivity 1 |
| `max_sensitivity` | 4 | Clamp; sensitivity ≤ 0 rejects |
| `deadband` | .012 rad/s | Subtracted from each rate's magnitude |
| `soft_threshold` | 0 | Below it a rate is scaled by \|rate\|/threshold (world preset: .05) |
| `max_gap` | .1 s | Longest accepted sample interval |
| `max_sample_age` | 0 (off) | Reject samples older than this relative to `now` (calibrated preset: .1) |
| `max_rate` | 0 (off) | Reject implausible samples (calibrated preset: 100 rad/s) |
| `yaw_mode` | `CU_GYRO_YAW_LOCAL` | `WORLD`: yaw around the real vertical (needs gravity) |
| `min_gravity`, `world_blend_none`, `world_blend_full` | .3, .5, .8 | World-yaw gravity validity and blend back to screen-up when lying on a side |
| `quarter_turn` | false | Wide display: device axes turned (x' = -y, y' = x) |
| `invert_x`, `invert_y` | false | Flip output |
| `calibrate_bias` | false | Raw-gyro bias from still periods |
| `stationary_limit`, `stationary_stability`, `calibration_time`, `calibration_samples` | .1, .035, .25 s, 8 | Calibration thresholds |

Presets: `cu_gyro_config_default` (view-frame look, the defaults above),
`cu_gyro_config_world` (world yaw, .05 soft band, `1.5 * 57.29578 / .066` counts/rad) and
`cu_gyro_config_calibrated` (raw gyro, bias calibration, no dead band, .1 s age, 100 rad/s
limit).

The `CUGyroLook` source wraps a Core Motion manager.

- `stepEnabled:dx:dy:` runs once per frame. Without `enabled`, a
  scene, a known orientation or a sensor, it stops the updates. Otherwise it starts them
  and returns the movement.
- `active`, `takeLookX:y:` and `takeLook:` let the app drive start, stop and draining
  itself.
- Properties:
  - `view` is the aim view. `frame` is used when there is no view.
  - `sensitivity` (1) and `updateInterval` (1/60).
  - `source`: `DeviceMotion`, or `RawGyro` paired with `calibrate_bias`.
  - `queueDelivery` (NO): poll the latest sample each frame, or integrate every sample on
    a private queue (thread-safe draining).
  - `requiresMotionUsageDescription`.
- Modern path, iOS 27: `CMMotionManager.deviceMotionBody = view`, and the frame is VIEW,
  so foldable displays and folds are handled by Core Motion.
- Fallback switch: `prefersViewRelativeMotion = NO`, an older OS, an older SDK or the raw
  source. The frame then comes from `view.window.windowScene.effectiveGeometry.interfaceOrientation`.
- A change of screen, orientation or native display size resets the clock. With
  `calibrate_bias` it restarts calibration.
- C API on a shared instance: `CUGyroLookAvailable`, `CUGyroLookSetConfig`,
  `CUGyroLookSetSensitivity`, `CUGyroLookSetFrame`, `CUGyroLookSetView`,
  `CUGyroLookSetViewRelative`, `CUGyroLookSetQueueDelivery(queue, hz)`,
  `CUGyroLookSetActive`, `CUGyroTakeLook(&dx, &dy)` and `CUGyroLookRecenter`.

### CUControllerBindings.h

`CUControllerBindingStore` keeps a dictionary in NSUserDefaults, keyed by device:

```
<defaultsKey>: {
  "<GCController.productCategory>/<vendorName or empty>": {
    "<mappingKey, default Buttons>": [action index per slot ...],
    "<any option key>": NSNumber override, ...
  }, ...
}
```

The default slot order is A, B, X, Y, right trigger, left trigger, left shoulder, right
shoulder. A mapping is used only if it has `slotCount` entries, all distinct, each equal
to an integer from 0 to `actionCount-1`. Otherwise `standardMapping` applies. A missing
option falls back to the app's global value.

- Pure transforms (for settings drafts): `profilesFromValue:`,
  `optionsForDevice:inProfiles:`, `mappingFromOptions:`, `isValidMapping:`,
  `profiles:bySettingValue:forOption:device:`, `profiles:byRemovingDevice:`,
  `mapping:byCyclingAction:unassignedSlot:newSlot:` (a remap gesture) and
  `+doubleOption:options:fallback:minimum:maximum:`.
- Defaults-backed: `storedProfiles`, `storeProfiles:`, `optionsForGamepad:`,
  `mappingForGamepad:`, `doubleOption:forGamepad:fallback:minimum:maximum:`,
  `setValue:forOption:gamepad:` and `resetGamepad:`.
- `+deviceKeyForGamepad:`, `+slotLabelsForGamepad:fallback:` (localized button names)
  and `+defaultSlotLabels`.
- C API through `CUControllerBindingStore.shared`:
  `CUControllerBindingsCurrentMapping(actions, capacity)` and
  `CUControllerBindingsCurrentOption("Key", fallback, min, max)`.

### CUTouchLayout.h (pure C)

Where every on-screen control goes, in one format for all ports. Layouts are constant
tables in the port (`cu_touch_layout` arrays). Players do not move controls and nothing is
saved: a layout change ships in a build.

- **Context**: the situation the game is in, named by the port (`"gameplay"`, `"menu"`,
  `"cinematic"`, `"race"`…). Each context has its own layouts.
- **Posture**: the screen shape. `CU_TOUCH_LANDSCAPE`, `PORTRAIT`, `SIDES` (both gutters
  beside a letterboxed picture), `PANEL` (controls on their own panel: Duo tabletop, half
  of a split screen) and `COVER` (the Duo's cover display). A layout lists the postures it
  serves.
- **Regions**: rectangles the port works out for the current screen. Region 0 is the
  control area (the safe area, minus whatever the port keeps clear); others are the port's
  own (a panel's toolbar row, one gutter). This is where each device's shape is handled:
  the same table works on every screen of that posture because it is relative to the
  regions.
- **A control** (`cu_touch_control`): a stable `name` (unique in its layout, a good
  accessibility id), the port's `action`, a `kind` (button, stick, pad, slider, strip),
  its `region`, an anchor `ax, ay` (fractions of the region, 0,0 top left), a centre
  offset `ox, oy` in points, a size `w, h` in points (`h` 0: same as `w`), the most it may
  grow to (`max_w`, `max_h`; 0: never grows), shared `options` (`CU_TOUCH_MAY_OVERHANG`,
  `CU_TOUCH_MAY_OVERLAP`, `CU_TOUCH_ROUND`: checked as a disc) and the port's own `flags`.
- **A layout** (`cu_touch_layout`): context, postures, the smallest control area it fits
  (`min_w`, `min_h`), a `reference` shorter side and a `max_scale`. In a bigger area the
  layout scales by `shorter side / reference` (from 1 to `max_scale`): offsets scale, so
  clusters keep their shape, and each control grows up to its maximum. Write a layout for
  the tightest area it serves; give a control a maximum where it should use spare room.

Calls:

- `cu_touch_layout_pick(layouts, n, context, posture, area)`: the first variant for that
  context and posture whose minimum size fits. List variants roomiest first.
- `cu_touch_layout_frames(layout, regions, n, frames)`: every control's frame (top-left
  origin, points), in table order. A control in an empty or missing region gets an empty
  frame (hidden). Without `CU_TOUCH_MAY_OVERHANG`, a frame is moved back inside its region.
- `cu_touch_control_frame`, `cu_touch_layout_scale`, `cu_touch_layout_find(layout, name)`.
- **Placed controls** (`cu_touch_placed`): what every layout produces for the current screen,
  with name, action, kind, `frame`, the `bounds` it must stay in, options and flags.
  `cu_touch_layout_place(layout, regions, n, placed)` resolves a table into them. A layout
  fitted to the space by code (keys that shrink to fill a grid, a choice of one column or
  two by the room left) fills them itself with the same names and kinds: it is still the
  same format to the overlay and the checks. Prefer a table; compute where the fit itself
  is the rule.
- `cu_touch_check(placed, n, min_target, gap, keep_out, k, issues, cap)` for host tests:
  each control inside its bounds with a finite frame, at least `min_target` points each
  way, `gap` points clear of the others (two `CU_TOUCH_ROUND` controls by distance), not
  over the keep-out rectangles (a HUD counter, a camera; `CU_TOUCH_MAY_OVERLAP` does not
  exempt a control from them), and named once. `cu_touch_layout_check` does the
  same for a table. `cu_touch_issue_describe(placed, n, context, issue, …)` prints one.
- **Floating sticks**, opt-in, one model for a stick's input and its drawing:
  `cu_touch_float_face(rest, area, x, y)` puts the face under a touch that picks the
  stick up anywhere in the port's capture region, kept inside `area`; its centre is the
  origin for the whole touch, for the input and the drawing (near an edge the origin is
  pulled in with the face). `cu_touch_stick_read(&stick, dx, dy, …)` turns the finger's
  offset from that origin into the reading and the knob's offset: `cu_touch_stick` holds
  `reach` (a full reading), `dead_zone` and `travel` (the knob's centre at a full
  reading, its edge on the base's rim), in points the port scales with its layout, and
  `axes` (`CU_TOUCH_AXES` for a stick, one axis for a slider). The reading is
  `cu_stick_radial` on the offset over `reach`; the knob is the reading times `travel`,
  so it holds still in the dead zone, stays on the rim past `reach`, pointing at the
  finger, and springs back when the port stops reading on release. The port keeps the
  touch, the capture region and what it does with the reading (an analog axis, or
  digital headings with `cu_stick_directions`). `cu_touch_rect_contains` hit-tests.
- `cu_touch_screens(&count)`: reference screens with their safe areas (iPhone SE,
  iPhone 16, 16 Pro Max, iPad mini, 11- and 13-inch iPads in landscape, the iPhones and
  the iPad mini in portrait; the Duo's
  cover, open display and tabletop panel). A port's layout test runs every layout on each
  of them through its own region code, so one change is checked on iPhone, iPad and Duo
  at once.

### CUMenuNavigation.h

- Events: `CU_MENU_ACTIVATE 1`, `BACK 2`, `UP 4`, `DOWN 8`, `LEFT 16` and `RIGHT 32`.
  Opt-in events: `PREVIOUS`/`NEXT` (shoulders),
  `PAGE_PREVIOUS`/`PAGE_NEXT` (triggers), `ALTERNATE` (X), `DETAIL` (Y), `MENU` and
  `OPTIONS`.
- Pure C core:
  - `cu_menu_nav_held(config, buttons, stick_x, stick_y)`: the left stick counts when it
    is strictly beyond `stick_threshold` (.65).
  - `cu_menu_nav_step(&state, config, device, held, now, &changed)` returns edges. The
    first frame on a new device returns nothing, and buttons held across the change stay
    silent until released.
  - `cu_menu_nav_first(pressed)` picks one event in this priority: back, activate, up,
    down, left, right, then the rest.
  - `cu_menu_key_event(hid_usage)` maps keys.
  - `cu_menu_nav_config`: `repeat_delay` and `repeat_interval` (0: no auto-repeat, the
    default), `repeat_mask` (directions) and `event_mask` (`CU_MENU_BASIC`).
- `CUMenuNavigation`:
  - Blocks: `handler(event)`, `deviceChanged(gamepad)`, `tick(navigation)` (runs before
    each display-link sample) and `shouldDispatch()` (state stays current while it
    returns NO).
  - `startWithPreferredFramesPerSecond:` (e.g. 30) and `stop`, or call
    `sampleGamepad:` / `sampleCurrentGamepad` yourself.
  - `+currentGamepad` and `+buttonsForGamepad:`.
- `CUMenuKeyboard`: `pressesBegan:handler:` maps the arrows, Return, keypad Enter and
  Escape, once per held key, and returns the unhandled presses for `super`.
  `pressesEnded:` and `pressesCancelled` clear held keys. `keyMap` can be replaced.

## Compatibility

- Targets iOS 16 (`UIWindowScene.effectiveGeometry`). GCMouse, GCKeyboard and controller
  haptics exist from iOS 14. A build for an older device class, such as an iPad mini 3
  on iOS 12, cannot use this module as is. Such a build would need the pure C cores only,
  with its own device glue.
- iOS 27 path: Core Motion `deviceMotionBody` (gyro). iOS 17.5 path: view-attached
  feedback generators. Both have explicit fallback switches.
- iPads without a Taptic Engine ignore touch haptics. Controllers without haptics log
  "<vendor> has no rumble" through `log`, and the haptics calls do nothing.
- The simulator has no motion sensors: `CUGyroLook.available` is NO.

## Verification

- `apple/Ports/Input/tests/run_tests.sh [out-dir]` runs the host tests on macOS:
  - the touch layout format (picking, frames, growth, regions, checks), with sanitizers;
  - the gyro core against a world-yaw reference and its checks;
  - equivalence with reference copies of the code the module replaced: the view-frame gyro
    look (`IOSGyroLook`), stick, mouse-axis and pointer-button code, and a raw-gyro
    calibration (`AppleGyroCalibration`);
  - menu navigation against a reference sampling rule;
  - the binding store's format and NSUserDefaults round trip, in an isolated suite.
- `apple/Ports/Input/tests/check_compile.sh [out-dir]` compiles every source for iOS
  device and simulator (arm64, iOS 16, `-Wall -Wextra -Werror`, guarded availability).
  It also compiles every header from C, C++, Objective-C and Objective-C++ with
  `-Wpedantic`.

## Adopting in the existing ports

These settings keep an existing port's behaviour and stored data unchanged when it moves
to the module.

- View-frame gyro look: `cu_gyro_config_default` and `CUGyroLook` (poll, 1/60 s,
  `view = aimView`), with sensitivity from the port's own setting.
- World-yaw gyro: `cu_gyro_config_world`, with `counts_per_radian` multiplied by the port's
  gyro speed, `soft_threshold` set to its tightening value and `quarter_turn` for a wide
  display. Use the queue delivery at 100 Hz and `CUGyroLookSetFrame` from its
  orientation: +1 is landscape left, -1 landscape right, 2 portrait.
- Calibrated raw gyro: `cu_gyro_config_calibrated` and `source = CUGyroSourceRawGyro`,
  with `requiresMotionUsageDescription = YES`. Feed `yaw_rate`, `pitch_rate` and
  `seconds` to the engine's gyro look input.
- Event pulses: register each event once with the port's values, for example events 0–4
  as (.28,.50,0), (.49,.64,0), (.88,.47,.055), (.42,.25,.036) and (.72,.18,.080).
- Continuous rumble: `CUControllerHapticsSetFollowsCurrentController(true)`,
  `CUControllerHapticsSetLevel(level)` each frame, and `log` for the port's own
  diagnostics lines.
- Bindings store: keep the port's defaults key, standard mapping and option keys, for
  example `@"GameControllerBindings"`, standard mapping `@[@0,@1,@2,@8,@4,@5,@6,@7]`,
  `actionCount` 9, and the option keys `GameStickSensitivity` (.25–2.5) and
  `GameStickDeadZone` (.04–.40). Keyboard bindings (a game action-map file) stay in the
  port.
- Menu navigation: the default configuration at the port's rate (for example 30 fps).
- Devices: `CUInputDevices` covers coalesced keyboard and mouse checks. Engine device
  enumeration (such as DirectInput) stays in the port.
