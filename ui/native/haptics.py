"""Subtle native haptic feedback for custom Toga mobile controls."""

# ----------------------------------------------------------------------------------------------------------------------
# AUTHORSHIP INFORMATION - THIS FILE BELONGS TO MARC-ANDRE VOYER HELPER FUNCTIONS CODEBASE

__author__ = 'Marc-André Voyer'
__copyright__ = 'Copyright (C) 2020-2026, Marc-André Voyer'
__license__ = "MIT License"
__maintainer__ = 'Marc-André Voyer'
__email__ = 'marcandre.voyer@gmail.com'
__status__ = 'Production'

# ----------------------------------------------------------------------------------------------------------------------


def feedback(widget, *, confirmed=False):
    """Play a selection tick, or a success confirmation when ``confirmed``.

    ``widget`` is any Toga widget or window of the running app. Returns whether a
    native driver was asked to play; other backends do nothing. The system's
    haptic settings decide whether the device actually vibrates.
    """
    impl = getattr(widget, '_impl', None)
    backend = type(impl).__module__
    if backend.startswith('toga_iOS.'):
        _apple_feedback(confirmed)
        return True
    if backend.startswith('toga_android.'):
        _android_feedback(widget, impl, confirmed)
        return True
    return False


def _apple_feedback(confirmed):
    from rubicon.objc import ObjCClass
    if confirmed:
        # UINotificationFeedbackTypeSuccess
        ObjCClass('UINotificationFeedbackGenerator').alloc().init().notificationOccurred(0)
    else:
        ObjCClass('UISelectionFeedbackGenerator').alloc().init().selectionChanged()


def _android_feedback(widget, impl, confirmed):
    from android.os import Build
    from android.view import HapticFeedbackConstants

    view = getattr(impl, 'native', None)
    if not hasattr(view, 'performHapticFeedback'):
        # Windows and non-view natives play through the activity's decor view.
        view = widget.app._impl.native.getWindow().getDecorView()
    effect = HapticFeedbackConstants.CLOCK_TICK
    if confirmed:
        effect = (HapticFeedbackConstants.CONFIRM if Build.VERSION.SDK_INT >= 30
                  else HapticFeedbackConstants.VIRTUAL_KEY)
    view.performHapticFeedback(effect)
