"""Mixed field callbacks keep sparse overrides and reset identities independent."""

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
from pathlib import Path
from unittest.mock import patch

from commonUtils.configuration.layered import LayeredSettings, read_values
from commonUtils.tests.qt_test_case import QtTestCase
from commonUtils.ui import pyside as qt
from commonUtils.ui.settings.layered_settings import LayeredSettingsEditor


class LayeredSettingsEditorTests(QtTestCase):
    def test_save_retains_form_focus_scroll_and_conflict_baselines_in_both_scopes(self):
        app = qt.QApplication.instance() or qt.QApplication([])
        for scope in ('personal', 'application'):
            with self.subTest(scope=scope), self.temporary_directory() as directory:
                defaults, personal = (Path(directory) / name for name in ('defaults.ini', 'personal.ini'))
                defaults.write_text('[First]\nname_str = First\n[Other]\nname_str = Second\n' +
                                    ''.join(f'field_{i}_str = value\n' for i in range(35)))
                editor = LayeredSettingsEditor(LayeredSettings(defaults, personal), scope=scope)
                editor.resize(500, 300)
                editor.sections.setCurrentIndex(1)
                editor.show()
                editor.activateWindow()
                field = editor.fields['Other', 'name_str']
                field.setText('Saved value')
                field.setFocus()
                self.wait_until(lambda: app.focusWidget() is field,
                                message='Settings field did not receive keyboard focus before save')
                field.setSelection(1, 4)
                scroll = editor.sections.currentWidget().verticalScrollBar()
                scroll.setValue(30)
                position = scroll.value()
                self.assertGreater(position, 0)
                fields = dict(editor.fields)
                page = editor.sections.currentWidget()
                with patch.object(editor, '_build', wraps=editor._build) as build:
                    self.assertTrue(editor.save(), editor.status.text())
                    build.assert_not_called()
                app.processEvents()
                self.assertEqual(editor.fields, fields)
                self.assertIs(editor.sections.currentWidget(), page)
                self.assertIs(app.focusWidget(), field)
                self.assertEqual(field.selectedText(), 'aved')
                self.assertEqual(scroll.value(), position)
                self.assertFalse(editor.pending)
                self.assertFalse(editor.save_button.isEnabled())
                field.setText('Second save')
                self.assertTrue(editor.save(), editor.status.text())
                self.assertEqual(read_values(editor.path)['Other', 'name_str'], 'Second save')
                editor.resets['Other', 'name_str'].click()
                if scope == 'personal':
                    self.assertTrue(editor.save())
                    self.assertNotIn(('Other', 'name_str'), read_values(personal))
                    self.assertEqual(field.text(), 'Second')
                    self.assertTrue(editor.resets['Other', 'name_str'].isHidden())
                field.setText('Must not overwrite external edit')
                editor.path.write_text(editor.path.read_text() + '\n[External]\nname_str = external\n')
                self.assertFalse(editor.save())
                self.assertTrue(editor.pending)
                self.assertIn('reload', editor.status.text().lower())
                editor.pending.clear()
                self.assertTrue(editor.reload(initial=True))
                self.assertIsNot(editor.fields['Other', 'name_str'], field)

    def test_rejected_save_keeps_unsaved_text_and_controls(self):
        with self.temporary_directory() as directory:
            defaults, personal = (Path(directory) / name for name in ('defaults.ini', 'personal.ini'))
            defaults.write_text('[Options]\nname_str = initial\n')
            editor = LayeredSettingsEditor(LayeredSettings(defaults, personal))
            field = editor.fields['Options', 'name_str']
            field.setText('  trim outer whitespace  ')
            self.assertFalse(editor.save())
            self.assertIs(editor.fields['Options', 'name_str'], field)
            self.assertEqual(field.text(), '  trim outer whitespace  ')
            self.assertTrue(editor.pending)
            self.assertFalse(personal.exists())

    def test_personal_settings_read_as_plain_labels_without_their_file(self):
        app = qt.QApplication.instance() or qt.QApplication([])
        with self.temporary_directory() as directory:
            defaults, personal = (Path(directory) / name for name in ('defaults.ini', 'personal.ini'))
            defaults.write_text('[Reader]\nline_spacing_int = 150\nremember_position_bool = true\n')
            editor = LayeredSettingsEditor(LayeredSettings(defaults, personal))
            form = editor.sections.currentWidget().widget().layout()
            labels = [form.itemAt(row, qt.QFormLayout.ItemRole.LabelRole).widget().text()
                      for row in range(form.rowCount())]
            self.assertEqual(labels, ['Line spacing', 'Remember position'])
            self.assertTrue(editor.path_label.isHidden(), 'No file path on a personal settings page')
            self.assertEqual(editor.fields['Reader', 'line_spacing_int'].toolTip(), '', 'No stored key names')
            self.assertNotIn('Inherited', editor.status.text())
            software = LayeredSettingsEditor(LayeredSettings(defaults, personal), scope='application')
            self.assertFalse(software.path_label.isHidden(), 'Software defaults still name their file')

    def test_color_swatch_follows_edits_and_blocked_reset(self):
        app = qt.QApplication.instance() or qt.QApplication([])
        with self.temporary_directory() as directory:
            defaults, personal = (Path(directory) / name for name in ('defaults.ini', 'personal.ini'))
            defaults.write_text('[Styling]\naccent_color_str = #204060\n')
            editor = LayeredSettingsEditor(LayeredSettings(defaults, personal))
            key = 'Styling', 'accent_color_str'
            field = editor.fields[key]
            button = next(b for b in field.parentWidget().findChildren(qt.QPushButton)
                          if b.accessibleName() == 'Choose accent color')

            def swatch():
                return button.icon().pixmap(16, 16).toImage().pixelColor(8, 8).name()

            self.assertEqual(swatch(), '#204060')
            field.setText('#13579b')
            self.assertEqual(swatch(), '#13579b')
            field.setText('invalid')
            self.assertTrue(button.icon().isNull())
            editor.resets[key].click()
            self.assertEqual(swatch(), '#204060')
            self.assertFalse(editor.pending)

    def test_reset_shows_only_for_a_stored_choice(self):
        app = qt.QApplication.instance() or qt.QApplication([])
        with self.temporary_directory() as directory:
            defaults, personal = (Path(directory) / name for name in ('defaults.ini', 'personal.ini'))
            defaults.write_text('[Options]\nsize_int = 16\n')
            editor = LayeredSettingsEditor(LayeredSettings(defaults, personal))
            identity = 'Options', 'size_int'
            self.assertTrue(editor.resets[identity].isHidden(), 'a field that follows its default has no reset')
            editor.fields[identity].setText('12')
            editor.fields[identity].setText('16')
            self.assertTrue(editor.save(), editor.status.text())
            self.assertEqual(read_values(personal)[identity], '16')
            self.assertFalse(editor.resets[identity].isHidden(), 'a chosen default is still a stored choice')
            editor.resets[identity].click()
            self.assertTrue(editor.save(), editor.status.text())
            self.assertTrue(editor.resets[identity].isHidden())
            self.assertNotIn(identity, read_values(personal))

    def test_mixed_controls_and_resets_keep_their_section_and_field(self):
        app = qt.QApplication.instance() or qt.QApplication([])
        with self.temporary_directory() as directory:
            defaults, personal = (Path(directory) / name for name in ('defaults.ini', 'personal.ini'))
            defaults.write_text('[Options]\nenabled_bool = true\nname_str = First\n'
                                'choice_mode = one\nchoice_choices_list-str = ["one", "two"]\n'
                                'note_str = first\n second\n[Other]\nname_str = Second\n')
            personal.write_text('[Options]\nenabled_bool = false\n')
            original = defaults.read_bytes()
            editor = LayeredSettingsEditor(LayeredSettings(defaults, personal))
            self.assertEqual(editor.pending, {})
            self.assertNotIn(('Options', 'choice_choices_list-str'), editor.fields)
            editor.fields['Options', 'name_str'].setText('Options edit')
            editor.fields['Other', 'name_str'].setText('Other edit')
            choice = editor.fields['Options', 'choice_mode']
            self.assertEqual([choice.itemText(index) for index in range(choice.count())], ['One', 'Two'],
                             'Choices read as words, not stored values')
            choice.setCurrentIndex(choice.findData('two'))
            editor.fields['Options', 'note_str'].setPlainText('Multiple\nlines')
            editor.fields['Options', 'enabled_bool'].setChecked(True)
            editor.resets['Options', 'enabled_bool'].click()
            self.assertTrue(editor.fields['Options', 'enabled_bool'].isChecked())
            self.assertEqual(editor.pending, {
                ('Options', 'name_str'): 'Options edit', ('Other', 'name_str'): 'Other edit',
                ('Options', 'choice_mode'): 'two', ('Options', 'note_str'): 'Multiple\nlines',
                ('Options', 'enabled_bool'): None,
            })
            self.assertTrue(editor.save(), editor.status.text())
            self.assertEqual(read_values(personal), {
                ('Options', 'name_str'): 'Options edit', ('Other', 'name_str'): 'Other edit',
                ('Options', 'choice_mode'): 'two', ('Options', 'note_str'): 'Multiple\nlines',
            })
            self.assertEqual(defaults.read_bytes(), original)
            saved = personal.read_bytes()
            self.assertTrue(editor.save())
            self.assertEqual(personal.read_bytes(), saved)
            app.processEvents()
