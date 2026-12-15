"""Reset-to-default controls bound to stored preferences."""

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
import os
os.environ.setdefault('TOGA_BACKEND', 'toga_dummy')
from importlib.util import find_spec
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

HAS_TOGA = find_spec('toga') is not None
if HAS_TOGA:
    import toga
    from commonUtils.configuration.preferences import INIPreferenceFile, Preference
    from commonUtils.ui.native.preference_reset import PreferenceReset, bind_preference


@unittest.skipUnless(HAS_TOGA, 'Reset controls require Toga')
class PreferenceResetTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = toga.App('Reset', 'org.example.reset')

    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.store = INIPreferenceFile(Path(temp.name) / 'app.ini', (
            Preference('font_size', 16), Preference('sound', True), Preference('theme', 'system'),
            Preference('volume', 0.5)), section='App')

    def bound(self, control, key, applied):
        def changed(widget, **kwargs):
            applied.append(widget.value)
            self.store.set(**{key: widget.value})
        control.on_change = changed
        bind_preference(control, self.store, key)
        button = toga.Button('↶')
        control._preference_reset.attach(button)
        return button

    def test_shown_only_while_stored_even_when_equal_to_the_default(self):
        switch = toga.Switch('Sound', value=True)
        applied = []
        button = self.bound(switch, 'sound', applied)
        self.assertEqual((button.style.visibility, button.enabled), ('hidden', False),
                         'following the default leaves an empty space, not a gap')
        switch.value = False
        switch.value = True
        self.assertEqual(self.store.stored, {'sound': 'true'})
        self.assertEqual(button.style.visibility, 'visible', 'a chosen value equal to the default is resettable')
        button.on_press()
        self.assertEqual(self.store.stored, {})
        self.assertEqual(button.style.visibility, 'hidden')

    def test_reset_applies_the_default_through_the_controls_own_handler(self):
        cases = (
            (toga.NumberInput(value=20), 'font_size', 16),
            (toga.Selection(items=['system', 'light', 'dark'], value='dark'), 'theme', 'system'),
            (toga.Slider(min=0, max=1, value=.9), 'volume', .5),
            (toga.Switch('Sound', value=False), 'sound', True),
        )
        for control, key, default in cases:
            with self.subTest(key=key):
                applied = []
                button = self.bound(control, key, applied)
                self.store.set(**{key: control.value})
                self.assertEqual(button.style.visibility, 'visible')
                applied.clear()
                button.on_press()
                self.assertEqual(applied, [control.value], 'the side effects of a tap ran once')
                self.assertEqual(control.value, default)
                self.assertFalse(self.store.is_set(key))
                self.assertEqual(button.style.visibility, 'hidden')

    def test_a_refused_value_keeps_the_stored_choice(self):
        selection = toga.Selection(items=['system', 'light', 'dark'], value='dark')
        self.store.set(theme='dark')

        def refuse(widget, **kwargs):
            widget.on_change = None
            widget.value = 'dark'
            widget.on_change = refuse
        selection.on_change = refuse
        reset = PreferenceReset(selection, self.store, 'theme')
        button = reset.attach(toga.Button('↶'))
        button.on_press()
        self.assertTrue(self.store.is_set('theme'))
        self.assertEqual(button.style.visibility, 'visible')

    def test_settings_stored_another_way_supply_is_set_and_reset(self):
        state = {'off': True}
        errors = []
        reset = PreferenceReset(None, self.store, is_set=lambda: state['off'],
                                reset=lambda: state.update(off=False), on_error=errors.append)
        button = reset.attach(toga.Button('↶'))
        self.assertEqual(button.style.visibility, 'visible')
        button.on_press()
        self.assertEqual(button.style.visibility, 'hidden')
        failing = PreferenceReset(None, self.store, is_set=lambda: True,
                                  reset=lambda: (_ for _ in ()).throw(OSError('Disk full')), on_error=errors.append)
        failing.attach(toga.Button('↶')).on_press()
        self.assertEqual([str(error) for error in errors], ['Disk full'])
        with self.assertRaises(ValueError):
            PreferenceReset(None, self.store)


if __name__ == '__main__':
    unittest.main()
