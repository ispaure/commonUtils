"""Form presentation preserves source text and retained field values."""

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
import unittest
from importlib.util import find_spec
HAS_TOGA = find_spec('toga') is not None
if HAS_TOGA:
    import toga
    from commonUtils.ui.native.forms import (wrap_text, fit_text, FittedLabel, collapsible,
                                              borderless_field, show_reset, group_rows)


@unittest.skipUnless(HAS_TOGA, 'Native form tests require Toga')
class NativeFormTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = toga.App('Forms', 'org.example.forms')

    def test_wrap_preserves_paragraphs_and_splits_long_identifiers(self):
        self.assertEqual(wrap_text('one two\n\nabcdefghij', 4, len), 'one\ntwo\n\nabcd\nefgh\nij')

    def test_refit_recovers_original_text_and_updates_async_messages(self):
        label = FittedLabel('A long status message')
        fit_text(label, 40)
        self.assertIn('\n', label.text)
        fit_text(label, 1000)
        self.assertEqual(label.text, 'A long status message')
        fit_text(label, 40)
        label.text = 'Replacement status'
        self.assertEqual(label._settings_source_text, 'Replacement status')
        fit_text(label, 1000)
        self.assertEqual(label.text, 'Replacement status')

    def test_collapsed_field_keeps_identity_value_and_notifies_after_layout(self):
        field = toga.TextInput(value='Unsaved value')
        mounted = []
        box, button = collapsible('Advanced', [field], changed=lambda box: mounted.append(len(box.children)))
        button.on_press()
        body = box.children[1]
        self.assertIs(body.children[0], field)
        field.value = 'Changed value'
        button.on_press()
        self.assertIsNone(body.parent)
        button.on_press()
        self.assertIs(box.children[1], body)
        self.assertEqual(field.value, 'Changed value')
        self.assertEqual(mounted, [2, 1, 2])


@unittest.skipUnless(HAS_TOGA, 'Form field tests require Toga')
class FormFieldTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = toga.App('Fields', 'org.example.fields')

    def test_reset_control_shows_only_for_a_stored_value(self):
        button = toga.Button('↺')
        show_reset(button, False)
        self.assertEqual(button.style.visibility, 'hidden')
        self.assertFalse(button.enabled)
        show_reset(button, True)
        self.assertEqual(button.style.visibility, 'visible')
        self.assertTrue(button.enabled)

    def test_borderless_field_marks_the_field(self):
        field = borderless_field(toga.NumberInput())
        self.assertTrue(field._form_borderless)

    def test_every_field_in_a_grouped_row_loses_its_outline(self):
        text, secret, choice = toga.TextInput(), toga.PasswordInput(), toga.Selection(items=['A'])
        notes = toga.MultilineTextInput()
        nested = toga.Box(children=[toga.Label('Name'), toga.Box(children=[text, secret])])
        group_rows([nested, choice, notes], surface=lambda widget, **kwargs: widget)
        for field in (text, secret, choice):
            self.assertTrue(getattr(field, '_form_borderless', False), field)
        self.assertFalse(getattr(notes, '_form_borderless', False), 'multi-line text keeps its frame')
