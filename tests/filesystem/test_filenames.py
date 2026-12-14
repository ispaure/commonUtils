"""Portable single-filename validation and sanitizing."""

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
import unittest

from commonUtils.filesystem.names import filename_error, is_windows_reserved_name, sanitize_filename


class FilenameTests(unittest.TestCase):
    def test_filename_error_applies_windows_rules_everywhere(self):
        self.assertEqual(filename_error('Chapter 1.md'), '')
        self.assertEqual(filename_error('été.txt'), '')
        for name in ('', '.', '..', 'a/b', 'a\\b', 'a:b', 'tab\tname', 'trailing.', 'trailing ', 'CON',
                     'nul.txt', 'com1 .log', 'CONIN$', 'LPT¹', 'x' * 256):
            with self.subTest(name=name):
                self.assertTrue(filename_error(name))
        self.assertEqual(filename_error('COM10'), '')
        self.assertEqual(filename_error('CONSOLE.txt'), '')

    def test_reserved_names_ignore_case_extension_and_trailing_stem_spaces(self):
        self.assertTrue(is_windows_reserved_name('Aux.tar.gz'))
        self.assertTrue(is_windows_reserved_name('prn .md'))
        self.assertFalse(is_windows_reserved_name('auxiliary'))

    def test_sanitize_filename_produces_a_valid_name(self):
        self.assertEqual(sanitize_filename('A/B: notes?'), 'A_B_ notes_')
        self.assertEqual(sanitize_filename(' .hidden. '), 'hidden')
        self.assertEqual(sanitize_filename('...', fallback='Notebook'), 'Notebook')
        self.assertEqual(sanitize_filename('CON'), '_CON')
        self.assertEqual(sanitize_filename('line\nbreak​'), 'line_break_')
        clipped = sanitize_filename('é' * 80, max_bytes=101)
        self.assertEqual(clipped, 'é' * 50)
        for title in ('A/B', 'nul', 'x' * 400, '\x00', 'tail. '):
            with self.subTest(title=title):
                self.assertEqual(filename_error(sanitize_filename(title)), '')


if __name__ == '__main__':
    unittest.main()
