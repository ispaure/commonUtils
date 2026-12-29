"""Filtered traversal preserves its depth, link and cancellation contracts."""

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
from tempfile import TemporaryDirectory
import unittest
from commonUtils.runtime.operations import OperationCancelled
from commonUtils.filesystem.traversal import scan_directory


class TraversalTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()

    def file(self, name):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(name)
        return path

    def test_scanning_filters_depth_hidden_and_does_not_follow_symlink_directories(self):
        a = self.file('a.txt');self.file('.hidden.txt');self.file('b.JPG')
        child = self.file('Folder/child.txt');self.file('Folder/Deep/deep.txt')
        (self.root / 'Link').symlink_to(child.parent, target_is_directory=True)
        self.assertEqual(scan_directory(self.root, mask='*.TXT'), [a])
        files = scan_directory(self.root, mask='*.txt', recursive=True, max_depth=1)
        self.assertEqual(set(files), {a, child})
        files = scan_directory(self.root, hidden=True, mask=r'.*\.txt$', regex=True)
        self.assertEqual(len(files), 2)
        with self.assertRaises(OperationCancelled):
            scan_directory(self.root, cancelled=lambda: True)


    def test_unicode_numeric_symbols_remain_text_in_natural_folder_order(self):
        for name in ('Set10', 'Set1²', 'Set٢', 'Set1②2', 'Set1³'):
            (self.root / name).mkdir()
        self.assertEqual([path.name for path in scan_directory(self.root, files=False, folders=True)],
                         ['Set1²', 'Set1³', 'Set1②2', 'Set٢', 'Set10'])

    def test_folder_selection_and_natural_order(self):
        self.file('Folder/page10.txt')
        self.file('Folder/page2.txt')
        self.assertEqual([path.name for path in scan_directory(self.root / 'Folder')],
                         ['page2.txt', 'page10.txt'])
        self.assertEqual(scan_directory(self.root, files=False, folders=True),
                         [self.root / 'Folder'])

    def test_optional_metadata_preserves_sorted_paths_and_symlink_identity(self):
        target = self.file('part10.txt')
        first = self.file('part2.txt')
        alias = self.root / 'part3.txt'
        alias.symlink_to(target)
        rows = scan_directory(self.root, include_stat=True)
        self.assertEqual([path for path, _ in rows], [first, alias, target])
        self.assertEqual([info.st_mode for _, info in rows],
                         [path.lstat().st_mode for path in (first, alias, target)])
