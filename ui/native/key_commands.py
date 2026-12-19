"""Hardware-keyboard commands for focusable native Toga views.

The host declares its commands and owns what they do. This module owns the
native plumbing: a UIKit responder that offers ``keyCommands`` (with
discoverability titles) while it is first responder, and an Android key
listener that fires once per key press while the view has window focus.
"""

# ----------------------------------------------------------------------------------------------------------------------
# AUTHORSHIP INFORMATION - THIS FILE BELONGS TO MARC-ANDRE VOYER HELPER FUNCTIONS CODEBASE

__author__ = 'Marc-André Voyer'
__copyright__ = 'Copyright (C) 2020-2026, Marc-André Voyer'
__license__ = "MIT License"
__maintainer__ = 'Marc-André Voyer'
__email__ = 'marcandre.voyer@gmail.com'
__status__ = 'Production'

# ----------------------------------------------------------------------------------------------------------------------

from dataclasses import dataclass

from commonUtils.ui.native.keyboard import native_value

# The UIKit action every command sends up the responder chain.
IOS_ACTION = 'commonUtilsKeyCommand:'
_IOS_COMMAND = 1 << 20  # UIKeyModifierCommand

_apple_responder = None


@dataclass(frozen=True)
class KeyCommand:
    """One primary-modifier shortcut: ⌘ on iOS, Ctrl on Android.

    ``key`` is a lowercase ASCII letter or digit. ``title`` is the iPadOS
    discoverability title. ``action`` is passed to the host's ``invoke``
    callback and defaults to ``key``.
    """
    key: str
    title: str
    action: object = None

    def __post_init__(self):
        key = self.key
        if not (isinstance(key, str) and len(key) == 1 and key.isascii() and key.isalnum() and key == key.lower()):
            raise ValueError(f'Key commands need one lowercase ASCII letter or digit, not {key!r}')
        if self.action is None:
            object.__setattr__(self, 'action', key)


class KeyCommandBinding:
    """One native command handler shared by every attached target.

    ``handler`` is the UIKit responder view on iOS and the
    ``View.OnKeyListener`` on Android. Each attached widget retains the binding.
    """

    def __init__(self, platform, handler, commands):
        self.platform, self.handler, self.commands = platform, handler, commands

    def attach(self, widget, *, focusable=True, click_focus=False):
        """Let ``widget`` take command focus.

        On iOS a tap on the view (observed without cancelling it) focuses the
        shared responder. On Android the view receives the shared key listener;
        ``focusable`` makes it focusable in touch mode and ``click_focus``
        requests focus on click, for views with no click or selection handling
        of their own (never an AdapterView).
        """
        native = widget._impl.native
        if self.platform == 'iOS':
            from rubicon.objc import ObjCClass, SEL
            gesture = ObjCClass('UITapGestureRecognizer').alloc().initWithTarget(
                self.handler, action=SEL('focusKeyCommands:'))
            gesture.cancelsTouchesInView = False
            native.userInteractionEnabled = True
            native.addGestureRecognizer(gesture)
        else:
            if focusable:
                native.setFocusableInTouchMode(True)
            native.setOnKeyListener(self.handler)
            if click_focus:
                native.setOnClickListener(_android_click_focus())
        widget._native_key_commands = self

    def focus(self, widget):
        if self.platform == 'iOS':
            self.handler.focusKeyCommands_(None)
        else:
            native = widget._impl.native
            if native.isShown():
                native.requestFocus()

    def focused(self, widget):
        if self.platform == 'iOS':
            return bool(native_value(self.handler.isFirstResponder))
        return bool(widget._impl.native.hasFocus())


def install(host, targets, commands, invoke, *, click_focus=()):
    """Bind ``commands`` to ``targets`` and return the binding, or None off iOS/Android.

    ``invoke(action)`` runs on the UI thread while a target holds focus and
    returns whether it handled the command; Android consumes handled key
    events, including their repeats and release. On iOS one responder view is
    added to ``host`` so it outlives targets that replace each other inside
    it. ``click_focus`` lists Android targets that should take focus on click.
    """
    commands = tuple(commands)
    keys = [command.key for command in commands]
    if len(set(keys)) != len(keys):
        raise ValueError('Each key command needs a distinct key')
    backend = type(host._impl).__module__
    if backend.startswith('toga_iOS.'):
        binding = KeyCommandBinding('iOS', _apple_responder_for(host, commands, invoke), commands)
    elif backend.startswith('toga_android.'):
        binding = KeyCommandBinding('android', _android_listener(commands, invoke), commands)
    else:
        return None
    for widget in targets:
        binding.attach(widget, click_focus=any(widget is item for item in click_focus))
    return binding


def binding_for(widget):
    """The binding attached to ``widget``, or None."""
    return getattr(widget, '_native_key_commands', None)


def focus(widget):
    """Give command focus to an attached target; other widgets are ignored."""
    binding = binding_for(widget)
    if binding is not None:
        binding.focus(widget)


def focused(widget):
    """Whether an attached target currently holds command focus."""
    binding = binding_for(widget)
    return binding is not None and binding.focused(widget)


def _apple_responder_for(host, commands, invoke):
    from rubicon.objc import ObjCClass, SEL, objc_id, objc_method, objc_property, ns_from_py

    global _apple_responder
    if _apple_responder is None:
        class CommonUtilsKeyCommandResponder(ObjCClass('UIView')):
            invoke = objc_property(object)
            commands = objc_property(object)

            @objc_method
            def canBecomeFirstResponder(self) -> bool:
                return True

            @objc_method
            def keyCommands(self) -> objc_id:
                if not native_value(self.isFirstResponder):
                    return None
                Key = ObjCClass('UIKeyCommand')
                native = []
                for command in self.commands:
                    item = Key.keyCommandWithInput(command.key, modifierFlags=_IOS_COMMAND,
                                                   action=SEL(IOS_ACTION))
                    item.discoverabilityTitle = command.title
                    native.append(item)
                return ns_from_py(native)

            @objc_method
            def commonUtilsKeyCommand_(self, item) -> None:
                if not native_value(self.isFirstResponder) or native_value(self.window) is None:
                    return
                key = str(item.input)
                command = next((command for command in self.commands if command.key == key), None)
                if command is not None:
                    self.invoke(command.action)

            @objc_method
            def focusKeyCommands_(self, gesture) -> None:
                if native_value(self.window) is not None:
                    self.becomeFirstResponder()

        _apple_responder = CommonUtilsKeyCommandResponder
    responder = _apple_responder.alloc().init()
    responder.invoke = invoke
    responder.commands = commands
    host._impl.native.addSubview(responder)
    return responder


def _android_listener(commands, invoke):
    from android.view import KeyEvent, View
    from java import dynamic_proxy

    by_code = {getattr(KeyEvent, 'KEYCODE_' + command.key.upper()): command for command in commands}

    class KeyCommandListener(dynamic_proxy(View.OnKeyListener)):
        def __init__(self):
            super().__init__()
            self.held = set()

        def onKey(self, view, code, event):
            command = by_code.get(code)
            if command is None:
                return False
            if event.getAction() == KeyEvent.ACTION_UP:
                handled = code in self.held
                self.held.discard(code)
                return handled
            if event.getAction() != KeyEvent.ACTION_DOWN or not event.hasModifiers(KeyEvent.META_CTRL_ON):
                return False
            if event.getRepeatCount():
                # A handled press keeps its repeats so they cannot reach other views.
                return code in self.held
            self.held.discard(code)
            if view.isShown() and view.hasWindowFocus() and invoke(command.action):
                self.held.add(code)
                return True
            return False

    return KeyCommandListener()


def _android_click_focus():
    from android.view import View
    from java import dynamic_proxy

    class FocusOnClick(dynamic_proxy(View.OnClickListener)):
        def onClick(self, view):
            view.requestFocus()

    return FocusOnClick()
