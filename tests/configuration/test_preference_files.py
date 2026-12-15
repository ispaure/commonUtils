"""Sparse preference files: stored choices, typed defaults and reset."""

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
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from commonUtils.configuration.preferences import (
    INIPreferenceFile, JSONPreferenceFile, Preference, preference_schema)

SCHEMA = (Preference('font_size', 16, minimum=12, maximum=32), Preference('justify', False),
          Preference('theme', 'system', choices=('system', 'light', 'dark')), Preference('zoom', 1.5))


class PreferenceTests(unittest.TestCase):
    def test_decode_follows_the_default_type_and_bounds(self):
        size, justify, theme, zoom = SCHEMA
        self.assertEqual(size.decode('20'), 20)
        self.assertIs(justify.decode('TRUE'), True)
        self.assertIs(justify.decode(False), False)
        self.assertEqual(zoom.decode('2'), 2.0)
        for preference, value in ((size, '40'), (size, 'x'), (size, True), (justify, 'yes'),
                                  (theme, 'blue'), (zoom, 'nan')):
            with self.subTest(key=preference.key, value=value), self.assertRaises(ValueError):
                preference.decode(value)
        self.assertEqual(justify.encode(True), 'true')
        self.assertEqual(size.encode('14'), '14')

    def test_schema_accepts_plain_defaults_and_rejects_duplicates(self):
        schema = preference_schema({'volume': 50, 'muted': Preference('muted', False)})
        self.assertEqual(schema['volume'].default, 50)
        with self.assertRaises(ValueError):
            preference_schema([Preference('a', 1), Preference('a', 2)])


class INIPreferenceFileTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / 'preferences.ini'

    def test_missing_file_uses_defaults_and_nothing_is_set(self):
        store = INIPreferenceFile(self.path, SCHEMA, section='App')
        self.assertEqual(store.value('font_size'), 16)
        self.assertFalse(store.is_set('font_size'))
        self.assertFalse(self.path.exists())

    def test_a_chosen_default_stays_set_until_reset(self):
        self.path.write_bytes(b'\xef\xbb\xbf# kept\n[Other]\nname = x\n')
        store = INIPreferenceFile(self.path, SCHEMA, section='App')
        store.set(font_size=12)
        self.assertTrue(store.is_set('font_size'))
        store.set(font_size=16)
        self.assertTrue(store.is_set('font_size'), 'a user-selected default is still a stored choice')
        self.assertEqual(INIPreferenceFile(self.path, SCHEMA, section='App').value('font_size'), 16)
        store.reset('font_size')
        self.assertFalse(store.is_set('font_size'))
        reread = INIPreferenceFile(self.path, SCHEMA, section='App')
        self.assertFalse(reread.is_set('font_size'))
        data = self.path.read_bytes()
        self.assertTrue(data.startswith(b'\xef\xbb\xbf# kept'))
        self.assertIn(b'name = x', data)

    def test_observers_hear_stored_and_removed_keys_until_their_owner_goes(self):
        store = INIPreferenceFile(self.path, SCHEMA, section='App')
        self.assertEqual(store.default('font_size'), 16)
        heard = []

        class Row:
            def refresh(self, keys):
                heard.append(('row', keys))

        row = Row()
        store.observe(row.refresh)
        stop = store.observe(lambda keys: heard.append(('plain', keys)))
        store.set(font_size=16)
        self.assertEqual(heard, [('row', {'font_size'}), ('plain', {'font_size'})],
                         'storing a value equal to the default is still a change of state')
        heard.clear()
        store.reset('font_size', 'justify')
        self.assertEqual(heard, [('row', {'font_size'}), ('plain', {'font_size'})])
        heard.clear()
        store.reset('font_size')
        self.assertEqual(heard, [], 'nothing was stored, so nothing changed')
        stop()
        del row
        store.set(justify=True)
        self.assertEqual(heard, [])

    def test_invalid_stored_value_reads_as_default_and_invalid_writes_fail(self):
        self.path.write_text('[App]\nfont_size = 99\n')
        store = INIPreferenceFile(self.path, SCHEMA, section='App')
        self.assertTrue(store.is_set('font_size'))
        self.assertEqual(store.value('font_size'), 16)
        with self.assertRaises(ValueError):
            store.set(theme='blue')

    def test_refuses_a_file_changed_since_it_was_read(self):
        store = INIPreferenceFile(self.path, SCHEMA, section='App')
        self.path.write_text('[App]\njustify = true\n')
        with self.assertRaises(OSError):
            store.set(font_size=20)
        self.assertEqual(self.path.read_text(), '[App]\njustify = true\n')

    def test_refuses_symbolic_links_and_oversized_files(self):
        target = Path(self.temp.name) / 'target.ini'
        target.write_text('[App]\n')
        self.path.symlink_to(target)
        with self.assertRaises(ValueError):
            INIPreferenceFile(self.path, SCHEMA, section='App')
        self.path.unlink()
        self.path.write_text('[App]\nnote = ' + 'x' * 100 + '\n')
        with self.assertRaises(ValueError):
            INIPreferenceFile(self.path, SCHEMA, section='App', max_bytes=64)

    def test_validate_can_refuse_a_save(self):
        store = INIPreferenceFile(self.path, SCHEMA, section='App')
        def refuse(values):
            if values.get('justify') == 'true':
                raise ValueError('not now')
        with self.assertRaises(ValueError):
            store.write({'justify': True}, validate=refuse)
        self.assertFalse(self.path.exists())


class JSONPreferenceFileTests(unittest.TestCase):
    def test_keeps_other_keys_and_native_types(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / 'profile.json'
            path.write_text(json.dumps({'name': 'Mittens', 'sound': True}))
            store = JSONPreferenceFile(path, {'sound': True, 'balance': 50})
            self.assertTrue(store.is_set('sound'))
            self.assertFalse(store.is_set('balance'))
            self.assertEqual(store.other('name'), 'Mittens')
            store.set(balance=50)
            self.assertTrue(store.is_set('balance'))
            store.reset('sound')
            self.assertEqual(json.loads(path.read_text()), {'name': 'Mittens', 'balance': 50})
            store.write({'name': 'Tabby'})
            self.assertEqual(JSONPreferenceFile(path, {'sound': True}).other('name'), 'Tabby')
            with self.assertRaises(ValueError):
                store.set(balance='loud')


if __name__ == '__main__':
    unittest.main()
