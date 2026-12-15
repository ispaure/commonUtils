"""Reset-to-default for settings controls bound to stored preferences."""

# ----------------------------------------------------------------------------------------------------------------------
# AUTHORSHIP INFORMATION - THIS FILE BELONGS TO MARC-ANDRE VOYER HELPER FUNCTIONS CODEBASE

__author__ = 'Marc-André Voyer'
__copyright__ = 'Copyright (C) 2020-2026, Marc-André Voyer'
__license__ = "MIT License"
__maintainer__ = 'Marc-André Voyer'
__email__ = 'marcandre.voyer@gmail.com'
__status__ = 'Production'

# ----------------------------------------------------------------------------------------------------------------------

from decimal import Decimal

from .forms import show_reset


def control_value(control, default):
    """The value ``control`` shows for a stored ``default`` (INI text or typed)."""
    import toga
    if isinstance(control, toga.Switch):
        return default is True or (isinstance(default, str) and default.strip().lower() == 'true')
    if isinstance(control, toga.NumberInput):
        return Decimal(str(default))
    if isinstance(control, toga.Slider):
        return float(default)
    if isinstance(control, toga.Selection):
        return str(default) if not isinstance(default, str) else default
    return '' if default is None else str(default)


def set_through_handler(control, value):
    """Show ``value`` and run the control's own change handler once.

    The handler applies and saves the value exactly as it does for a tap, so a
    reset reuses every side effect a setting already has.
    """
    handler = control.on_change
    control.on_change = None
    try:
        control.value = value
    finally:
        # Toga wraps a handler when it is assigned; give back the original.
        control.on_change = getattr(handler, '_raw', handler)
    if control.on_change is not None:
        control.on_change()  # The wrapped handler receives its widget.


class PreferenceReset:
    """The reset-to-default control of one setting.

    ``store`` is a preference store with ``is_set(key)``, ``reset(*keys)``,
    ``default(key)`` and ``observe(callback)``, such as commonUtils
    ``PreferenceFile``. The button shows while any of ``keys`` is stored, even
    with a value equal to the default, and is hidden with its space kept when
    the setting follows its default, so the row never shifts.

    Pressing it shows the default on ``control`` through the control's own
    change handler, which applies and saves it like a tap, then removes the
    stored keys so the setting follows its default again. ``value(default)``
    converts the default for controls that show something else (a label for a
    stored key, say). Settings stored another way pass ``is_set()`` and
    ``reset()`` instead; the button then refreshes after every save.
    """

    def __init__(self, control, store, *keys, value=None, is_set=None, reset=None, on_error=None):
        if not keys and (is_set is None or reset is None):
            raise ValueError('Name the stored keys, or pass is_set and reset.')
        self.control, self.store, self.keys = control, store, keys
        self._value, self._is_set, self._reset, self.on_error = value, is_set, reset, on_error
        self.button = None
        observe = getattr(store, 'observe', None)
        self._stop = observe(self.refresh) if observe is not None else None

    @property
    def stored(self):
        if self._is_set is not None:
            return bool(self._is_set())
        return any(self.store.is_set(key) for key in self.keys)

    def attach(self, button):
        """Use ``button`` (the app's own icon button) as this reset control."""
        button.on_press = self.press
        button._preference_reset = self
        self.button = button
        self.refresh()
        return button

    def refresh(self, keys=None):
        if self.button is None:
            return
        if keys is not None and self._is_set is None and not set(keys) & set(self.keys):
            return
        show_reset(self.button, self.stored)

    def press(self, widget=None, **kwargs):
        try:
            if self._reset is not None:
                self._reset()
            else:
                default = self.store.default(self.keys[0])
                value = self._value(default) if self._value is not None else control_value(self.control, default)
                set_through_handler(self.control, value)
                if self.control.value != value:
                    return  # The handler refused the value and restored the stored one.
                self.store.reset(*self.keys)
        except (OSError, ValueError) as error:
            if self.on_error is None:
                raise
            self.on_error(error)
        finally:
            self.refresh()


def bind_preference(control, store, *keys, **options):
    """Give ``control`` a ``PreferenceReset``; the settings row lays it out."""
    control._preference_reset = PreferenceReset(control, store, *keys, **options)
    return control
