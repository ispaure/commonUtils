# Native haptics and hardware key commands

This guide is for Toga mobile hosts that want subtle touch feedback or
hardware-keyboard shortcuts on iOS and Android. Both modules load no toolkit
on import and do nothing on other backends, so desktop and `toga_dummy` tests
can call them unchanged. The host decides when feedback plays, which commands
exist and what they do.

## Haptic feedback

`commonUtils.ui.native.haptics.feedback(widget, *, confirmed=False)` plays one
selection tick, or a success confirmation when `confirmed` is true. `widget` is
any widget or window of the running app; the backend is read from its `_impl`.

| Backend | Selection tick | Confirmation |
| --- | --- | --- |
| iOS | `UISelectionFeedbackGenerator.selectionChanged` | `UINotificationFeedbackGenerator` success |
| Android | `CLOCK_TICK` on the widget's view | `CONFIRM` (API 30+), else `VIRTUAL_KEY` |

On Android a window, or a widget whose native object is not a `View`, plays
through the activity's decor view. The call returns whether a native driver
was asked to play; system haptic settings still decide whether the device
vibrates. Each call creates its generator, so use it for discrete taps and
completions rather than continuous scrubbing.

```python
from commonUtils.ui.native.haptics import feedback

def select_source(widget, **kwargs):
    feedback(widget)                 # host-owned choice of when to tick

feedback(app.main_window, confirmed=True)   # after a save succeeds
```

## Hardware key commands

`commonUtils.ui.native.key_commands` binds a declarative list of
primary-modifier shortcuts (⌘ on iOS, Ctrl on Android) to focusable views.

```python
from commonUtils.ui.native.key_commands import KeyCommand, install, focus, focused

COMMANDS = (KeyCommand('x', 'Cut files'), KeyCommand('v', 'Paste move here', action='paste'))

binding = install(browser_box, (list_view, empty_label), COMMANDS, handle,
                  click_focus=(empty_label,))
```

- `KeyCommand(key, title, action=None)`: `key` is one lowercase ASCII letter or
  digit; `title` is the iPadOS discoverability title shown while ⌘ is held;
  `action` (default `key`) is what the host's callback receives. Keys must be
  distinct within one binding. Shift, Option/Alt, plain keys and special keys
  such as arrows are not supported.
- `install(host, targets, commands, invoke, *, click_focus=())` returns a
  `KeyCommandBinding`, or `None` off iOS and Android. `invoke(action)` runs on
  the UI thread while a target holds focus and returns whether it handled the
  command.
- `binding.attach(widget, *, focusable=True, click_focus=False)` adds a later
  target, such as controls inside a tile that should forward to the same handler.
- `binding_for(widget)`, `focus(widget)` and `focused(widget)` look up a
  target's binding; `focus` and `focused` ignore widgets without one.

Each attached widget retains its binding. Drop the widgets (or replace their
native listeners) to retire it; there is no separate dispose step.

### iOS

`install` adds one hidden `UIView` responder to `host`'s native view, so it
survives targets that replace each other inside the host (rows, tiles, an empty
label). Every target gets a tap gesture that observes without cancelling touches
and makes the responder first responder; labels have user interaction enabled
for this. The responder returns its `UIKeyCommand`s only while it is first
responder, and its action (`IOS_ACTION`, `commonUtilsKeyCommand:`) reaches the
host only while the responder is in a window. Opening a text field takes first
responder away, so text editing keeps its own ⌘X and ⌘V.

### Android

One `View.OnKeyListener` is shared by all targets. A press fires `invoke` once
when exactly Ctrl is held and the view is shown with window focus. When the
host handles it, the key's repeats and release are consumed too, so they cannot
reach another view; unhandled keys pass through. `focusable` makes a target
focusable in touch mode. `click_focus` targets request focus on click; list
it only for views without click or selection handling of their own, never an
`AdapterView`. Hosts give lists focus from their selection handlers by calling
`focus(widget)`.

## Validation

`tests/native/test_native_input_feedback.py` covers backend selection, both
haptic drivers and API levels, command validation, Android press/repeat/release
consumption and focus, and the iOS responder, gestures, discoverability and
action gating with fakes. Real keyboard delivery and vibration need a device or
simulator run in the consumer.

[Native Toga components](native.md)
