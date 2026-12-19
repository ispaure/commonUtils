"""Native haptics and hardware key commands drive only their own backend."""

# ----------------------------------------------------------------------------------------------------------------------
# AUTHORSHIP INFORMATION - THIS FILE BELONGS TO MARC-ANDRE VOYER HELPER FUNCTIONS CODEBASE

__author__ = 'Marc-André Voyer'
__copyright__ = 'Copyright (C) 2020-2026, Marc-André Voyer'
__license__ = "MIT License"
__maintainer__ = 'Marc-André Voyer'
__email__ = 'marcandre.voyer@gmail.com'
__status__ = 'Production'

# ----------------------------------------------------------------------------------------------------------------------

from commonUtils.testing.stages import TestStage

TEST_STAGE = TestStage.REGRESSION
import sys
from types import SimpleNamespace as NS
import unittest
from unittest.mock import Mock, patch

from commonUtils.ui.native import haptics, key_commands
from commonUtils.ui.native.key_commands import IOS_ACTION, KeyCommand

CONFIRM, VIRTUAL_KEY, CLOCK_TICK = 16, 1, 4
DOWN, UP, CTRL = 0, 1, 0x1000
CODES = {'KEYCODE_X': 52, 'KEYCODE_V': 50, 'KEYCODE_7': 14}


def impl(module, native=None):
    implementation = type('Impl', (), {'__module__': module})()
    implementation.native = native
    return implementation


def widget(module, native=None, **extra):
    return NS(_impl=impl(module, native), **extra)


class HapticFeedbackTests(unittest.TestCase):
    def test_other_backends_do_nothing_and_import_no_drivers(self):
        with patch.dict(sys.modules, {'rubicon.objc': None, 'android.view': None}):
            self.assertFalse(haptics.feedback(widget('toga_dummy.widgets.button')))
            self.assertFalse(haptics.feedback(NS()))

    def test_ios_plays_selection_tick_or_success_notification(self):
        selection, notification = Mock(), Mock()
        classes = {'UISelectionFeedbackGenerator': selection, 'UINotificationFeedbackGenerator': notification}
        objc = NS(ObjCClass=lambda name: NS(alloc=lambda: NS(init=lambda: classes[name])))
        with patch.dict(sys.modules, {'rubicon.objc': objc}):
            self.assertTrue(haptics.feedback(widget('toga_iOS.widgets.button')))
            selection.selectionChanged.assert_called_once_with()
            notification.notificationOccurred.assert_not_called()
            self.assertTrue(haptics.feedback(widget('toga_iOS.window'), confirmed=True))
            notification.notificationOccurred.assert_called_once_with(0)
            selection.selectionChanged.assert_called_once_with()

    def android(self, sdk):
        return {'android.os': NS(Build=NS(VERSION=NS(SDK_INT=sdk))),
                'android.view': NS(HapticFeedbackConstants=NS(
                    CONFIRM=CONFIRM, VIRTUAL_KEY=VIRTUAL_KEY, CLOCK_TICK=CLOCK_TICK))}

    def test_android_view_plays_tick_and_confirmation_by_api_level(self):
        for sdk, confirmation in ((30, CONFIRM), (29, VIRTUAL_KEY)):
            with self.subTest(sdk=sdk), patch.dict(sys.modules, self.android(sdk)):
                native = NS(performHapticFeedback=Mock())
                button = widget('toga_android.widgets.button', native)
                self.assertTrue(haptics.feedback(button))
                self.assertTrue(haptics.feedback(button, confirmed=True))
                self.assertEqual([call.args for call in native.performHapticFeedback.call_args_list],
                                 [(CLOCK_TICK,), (confirmation,)])

    def test_android_window_plays_through_the_activity_decor_view(self):
        decor = NS(performHapticFeedback=Mock())
        activity = NS(getWindow=lambda: NS(getDecorView=lambda: decor))
        window = widget('toga_android.window', object(), app=NS(_impl=NS(native=activity)))
        with patch.dict(sys.modules, self.android(34)):
            self.assertTrue(haptics.feedback(window, confirmed=True))
        decor.performHapticFeedback.assert_called_once_with(CONFIRM)


class KeyCommandDeclarationTests(unittest.TestCase):
    def test_action_defaults_to_key_and_keys_are_validated(self):
        self.assertEqual(KeyCommand('x', 'Cut').action, 'x')
        self.assertEqual(KeyCommand('7', 'Seven', action='jump').action, 'jump')
        for key in ('X', 'xy', '', ' ', '[', 'é', None):
            with self.subTest(key=key), self.assertRaises(ValueError):
                KeyCommand(key, 'Bad')

    def test_other_backends_return_none_and_leave_targets_unbound(self):
        target = widget('toga_dummy.widgets.box')
        self.assertIsNone(key_commands.install(widget('toga_dummy.widgets.box'), [target],
                                               [KeyCommand('x', 'Cut')], Mock()))
        self.assertIsNone(key_commands.binding_for(target))
        key_commands.focus(target)
        self.assertFalse(key_commands.focused(target))

    def test_duplicate_keys_are_rejected(self):
        with self.assertRaises(ValueError):
            key_commands.install(widget('toga_dummy.widgets.box'), [],
                                 [KeyCommand('x', 'Cut'), KeyCommand('x', 'Again', action='again')], Mock())


class AndroidKeyCommandTests(unittest.TestCase):
    def setUp(self):
        class View:
            OnKeyListener = OnClickListener = object
        modules = {'android.view': NS(View=View, KeyEvent=NS(ACTION_DOWN=DOWN, ACTION_UP=UP,
                                                             META_CTRL_ON=CTRL, **CODES)),
                   'java': NS(dynamic_proxy=lambda interface: object)}
        patcher = patch.dict(sys.modules, modules)
        patcher.start()
        self.addCleanup(patcher.stop)

    def native(self):
        return NS(setFocusableInTouchMode=Mock(), setOnKeyListener=Mock(), setOnClickListener=Mock(),
                  isShown=Mock(return_value=True), hasWindowFocus=Mock(return_value=True),
                  requestFocus=Mock(), hasFocus=Mock(return_value=False))

    def event(self, action, meta=CTRL, repeat=0):
        return NS(getAction=lambda: action, getRepeatCount=lambda: repeat,
                  hasModifiers=lambda flags: flags == meta)

    def test_targets_share_one_listener_and_only_blank_views_focus_on_click(self):
        listing, blank = (widget('toga_android.widgets.detailedlist', self.native()),
                          widget('toga_android.widgets.label', self.native()))
        binding = key_commands.install(widget('toga_android.widgets.box'), [listing, blank],
                                       [KeyCommand('x', 'Cut')], Mock(), click_focus=[blank])
        listener = binding.handler
        for target in (listing, blank):
            target._impl.native.setFocusableInTouchMode.assert_called_once_with(True)
            target._impl.native.setOnKeyListener.assert_called_once_with(listener)
            self.assertIs(key_commands.binding_for(target), binding)
        listing._impl.native.setOnClickListener.assert_not_called()
        click = blank._impl.native.setOnClickListener.call_args.args[0]
        clicked = NS(requestFocus=Mock())
        click.onClick(clicked)
        clicked.requestFocus.assert_called_once_with()

        extra = widget('toga_android.widgets.button', self.native())
        binding.attach(extra, focusable=False)
        extra._impl.native.setFocusableInTouchMode.assert_not_called()
        extra._impl.native.setOnKeyListener.assert_called_once_with(listener)

    def test_handled_press_fires_once_and_consumes_its_repeats_and_release(self):
        invoke = Mock(return_value=True)
        target = widget('toga_android.widgets.detailedlist', self.native())
        listener = key_commands.install(widget('toga_android.widgets.box'), [target],
                                        [KeyCommand('x', 'Cut'), KeyCommand('v', 'Paste', action='paste')],
                                        invoke).handler
        view = target._impl.native
        x, v = CODES['KEYCODE_X'], CODES['KEYCODE_V']
        self.assertTrue(listener.onKey(view, x, self.event(DOWN)))
        self.assertTrue(listener.onKey(view, x, self.event(DOWN, repeat=1)))
        self.assertTrue(listener.onKey(view, x, self.event(UP)))
        self.assertFalse(listener.onKey(view, x, self.event(UP)))
        self.assertTrue(listener.onKey(view, v, self.event(DOWN)))
        self.assertEqual([call.args for call in invoke.call_args_list], [('x',), ('paste',)])

    def test_unmodified_unknown_hidden_or_unhandled_keys_pass_through(self):
        invoke = Mock(return_value=False)
        target = widget('toga_android.widgets.detailedlist', self.native())
        listener = key_commands.install(widget('toga_android.widgets.box'), [target],
                                        [KeyCommand('x', 'Cut')], invoke).handler
        view, x = target._impl.native, CODES['KEYCODE_X']
        self.assertFalse(listener.onKey(view, x, self.event(DOWN, meta=0)))
        self.assertFalse(listener.onKey(view, CODES['KEYCODE_7'], self.event(DOWN)))
        invoke.assert_not_called()
        self.assertFalse(listener.onKey(view, x, self.event(DOWN)))
        invoke.assert_called_once_with('x')
        self.assertFalse(listener.onKey(view, x, self.event(DOWN, repeat=1)))
        self.assertFalse(listener.onKey(view, x, self.event(UP)))
        view.isShown.return_value = False
        invoke.return_value = True
        self.assertFalse(listener.onKey(view, x, self.event(DOWN)))
        invoke.assert_called_once_with('x')

    def test_focus_requests_only_shown_views(self):
        target = widget('toga_android.widgets.detailedlist', self.native())
        key_commands.install(widget('toga_android.widgets.box'), [target], [KeyCommand('x', 'Cut')], Mock())
        native = target._impl.native
        native.isShown.return_value = False
        key_commands.focus(target)
        native.requestFocus.assert_not_called()
        native.isShown.return_value = True
        key_commands.focus(target)
        native.requestFocus.assert_called_once_with()
        native.hasFocus.return_value = True
        self.assertTrue(key_commands.focused(target))


class AppleKeyCommandTests(unittest.TestCase):
    def setUp(self):
        class NativeView:
            @classmethod
            def alloc(cls):
                return cls()

            def init(self):
                self.isFirstResponder, self.window = False, None
                self.becomeFirstResponder = Mock(side_effect=lambda: setattr(self, 'isFirstResponder', True))
                return self

        self.gestures = []

        def gesture(target, action):
            created = NS(target=target, action=action)
            self.gestures.append(created)
            return created

        def key_command(input, modifierFlags, action):
            return NS(input=input, modifierFlags=modifierFlags, action=action)

        classes = {'UIView': NativeView,
                   'UITapGestureRecognizer': NS(alloc=lambda: NS(initWithTarget=gesture)),
                   'UIKeyCommand': NS(keyCommandWithInput=key_command)}
        objc = NS(ObjCClass=classes.__getitem__, SEL=lambda name: name, objc_id=object,
                  objc_method=lambda method: method, objc_property=lambda kind: None,
                  ns_from_py=lambda value: value)
        patchers = (patch.dict(sys.modules, {'rubicon.objc': objc}),
                    patch.object(key_commands, '_apple_responder', None))
        for patcher in patchers:
            patcher.start()
            self.addCleanup(patcher.stop)

    def install(self, invoke):
        self.host = widget('toga_iOS.widgets.box', NS(addSubview=Mock()))
        self.targets = [widget('toga_iOS.widgets.detailedlist', NS(addGestureRecognizer=Mock())),
                        widget('toga_iOS.widgets.label', NS(addGestureRecognizer=Mock()))]
        return key_commands.install(self.host, self.targets,
                                    [KeyCommand('x', 'Cut files'), KeyCommand('v', 'Paste', action='paste')],
                                    invoke)

    def test_one_responder_joins_the_host_and_every_target_taps_it_into_focus(self):
        binding = self.install(Mock())
        responder = binding.handler
        self.host._impl.native.addSubview.assert_called_once_with(responder)
        for target, gesture in zip(self.targets, self.gestures):
            native = target._impl.native
            native.addGestureRecognizer.assert_called_once_with(gesture)
            self.assertTrue(native.userInteractionEnabled)
            self.assertFalse(gesture.cancelsTouchesInView)
            self.assertEqual((gesture.target, gesture.action), (responder, 'focusKeyCommands:'))
            self.assertIs(key_commands.binding_for(target), binding)

        key_commands.focus(self.targets[0])
        responder.becomeFirstResponder.assert_not_called()
        responder.window = object()
        key_commands.focus(self.targets[1])
        responder.becomeFirstResponder.assert_called_once_with()
        self.assertTrue(key_commands.focused(self.targets[0]))

    def test_commands_are_offered_with_titles_only_while_focused(self):
        responder = self.install(Mock()).handler
        self.assertIsNone(responder.keyCommands())
        responder.isFirstResponder = lambda: True
        offered = responder.keyCommands()
        self.assertEqual([(item.input, item.modifierFlags, item.action, item.discoverabilityTitle)
                          for item in offered],
                         [('x', 1 << 20, IOS_ACTION, 'Cut files'), ('v', 1 << 20, IOS_ACTION, 'Paste')])

    def test_actions_reach_the_host_only_while_focused_in_a_window(self):
        invoke = Mock()
        responder = self.install(invoke).handler
        x, v = NS(input='x'), NS(input='v')
        responder.commonUtilsKeyCommand_(x)
        responder.isFirstResponder = True
        responder.commonUtilsKeyCommand_(x)
        invoke.assert_not_called()
        responder.window = object()
        responder.commonUtilsKeyCommand_(x)
        responder.commonUtilsKeyCommand_(v)
        responder.commonUtilsKeyCommand_(NS(input='q'))
        self.assertEqual([call.args for call in invoke.call_args_list], [('x',), ('paste',)])


if __name__ == '__main__':
    unittest.main()
