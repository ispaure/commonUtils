"""Qt's bundled FFmpeg finds the bzip2 name it was linked against on Linux."""

# ----------------------------------------------------------------------------------------------------------------------
# AUTHORSHIP INFORMATION - THIS FILE BELONGS TO MARC-ANDRE VOYER HELPER FUNCTIONS CODEBASE

__author__ = 'Marc-André Voyer'
__copyright__ = 'Copyright (C) 2026, Marc-André Voyer'
__license__ = "MIT License"
__maintainer__ = 'Marc-André Voyer'
__email__ = 'marcandre.voyer@gmail.com'
__status__ = 'Production'

# ----------------------------------------------------------------------------------------------------------------------

from commonUtils.testing.stages import TestStage

TEST_STAGE = TestStage.REGRESSION

from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import os
import sys
import unittest

from commonUtils.ui.pyside import media_libraries as media


class MediaLibraryTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.qt = self.root / 'Qt' / 'lib'
        self.qt.mkdir(parents=True)
        (self.qt / 'libavformat.so.63').write_bytes(b'')
        self.system = self.root / 'usr' / 'lib64'
        self.system.mkdir(parents=True)
        (self.system / 'libbz2.so.1.0.8').write_bytes(b'')
        (self.system / 'libbz2.so.1').symlink_to('libbz2.so.1.0.8')

    def ensure(self, *, expected_loads=False, system=True):
        target = self.system / 'libbz2.so.1' if system else None
        with patch.object(media, '_loads', lambda name: expected_loads and name == media.EXPECTED), \
                patch.object(media, 'system_bzip2', lambda: target):
            return media.ensure_ffmpeg_libraries(self.qt, platform='linux')

    @unittest.skipIf(sys.platform == 'win32', 'Symlinks need privileges on Windows')
    def test_links_the_system_library_under_the_expected_name(self):
        link = self.ensure()
        self.assertEqual(link, self.qt / 'libbz2.so.1.0')
        self.assertEqual(os.readlink(link), str(self.system / 'libbz2.so.1'))
        self.assertTrue(link.exists())
        self.assertEqual(sorted(p.name for p in self.qt.iterdir()), ['libavformat.so.63', 'libbz2.so.1.0'])
        self.assertIsNone(self.ensure(), 'A working link is left alone')

    @unittest.skipIf(sys.platform == 'win32', 'Symlinks need privileges on Windows')
    def test_replaces_a_link_whose_target_went_away(self):
        (self.qt / 'libbz2.so.1.0').symlink_to(self.root / 'gone')
        link = self.ensure(expected_loads=True)
        self.assertEqual(os.readlink(link), str(self.system / 'libbz2.so.1'))

    def test_leaves_systems_that_already_provide_the_name(self):
        self.assertIsNone(self.ensure(expected_loads=True))
        self.assertFalse(os.path.lexists(self.qt / 'libbz2.so.1.0'))

    def test_does_nothing_without_ffmpeg_system_bzip2_or_linux(self):
        self.assertIsNone(self.ensure(system=False))
        self.assertIsNone(media.ensure_ffmpeg_libraries(self.qt, platform='darwin'))
        (self.qt / 'libavformat.so.63').unlink()
        self.assertIsNone(self.ensure())
        self.assertEqual(list(self.qt.iterdir()), [])

    @unittest.skipIf(sys.platform == 'win32', 'Symlinks need privileges on Windows')
    def test_read_only_environment_keeps_qt_fallback(self):
        with patch.object(Path, 'symlink_to', side_effect=PermissionError):
            self.assertIsNone(self.ensure())
        self.assertEqual([p.name for p in self.qt.iterdir()], ['libavformat.so.63'])


if __name__ == '__main__':
    unittest.main()
