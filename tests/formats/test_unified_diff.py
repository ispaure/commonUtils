"""Unified-diff hunk header parsing."""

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

from commonUtils.formats.unified_diff import HunkHeader, iter_hunk_headers, parse_hunk_header


class UnifiedDiffTests(unittest.TestCase):
    def test_headers_default_omitted_counts_to_one_and_ignore_section_text(self):
        self.assertEqual(parse_hunk_header('@@ -3,4 +5,6 @@ def main():\n'), HunkHeader(3, 4, 5, 6))
        self.assertEqual(parse_hunk_header('@@ -1 +1 @@'), HunkHeader(1, 1, 1, 1))
        self.assertEqual(parse_hunk_header('@@ -0,0 +1,2 @@'), HunkHeader(0, 0, 1, 2))
        for line in (' @@ -1 +1 @@', '@@ -a +1 @@', '+@@ -1 +1 @@', '--- a/file'):
            with self.subTest(line=line):
                self.assertIsNone(parse_hunk_header(line))

    def test_iterates_headers_at_line_starts_only(self):
        patch = ('--- a/f\n+++ b/f\n@@ -1,2 +1,2 @@\n-a\n+b\n c\n'
                 ' context mentioning @@ -9 +9 @@\n@@ -10 +10,0 @@\n-x\n')
        self.assertEqual(list(iter_hunk_headers(patch)), [HunkHeader(1, 2, 1, 2), HunkHeader(10, 1, 10, 0)])


if __name__ == '__main__':
    unittest.main()
