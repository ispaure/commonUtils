"""Named desktop spacing keeps the scale panels already use."""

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
from commonUtils.ui.appearance import spacing


class SpacingTests(unittest.TestCase):
    def test_scale_is_ascending_and_matches_existing_layout_values(self):
        scale = (spacing.NONE, spacing.HAIRLINE, spacing.TIGHT, spacing.NORMAL,
                 spacing.RELAXED, spacing.GROUP, spacing.SECTION)
        self.assertEqual(scale, (0, 2, 4, 6, 8, 12, 16))

    def test_margins_accept_one_two_or_four_values(self):
        self.assertEqual(spacing.margins(12), (12, 12, 12, 12))
        self.assertEqual(spacing.margins(12, 8), (12, 8, 12, 8))
        self.assertEqual(spacing.margins(8, 4, 4, 2), (8, 4, 4, 2))
        self.assertEqual(spacing.NO_MARGINS, (0, 0, 0, 0))


if __name__ == '__main__':
    unittest.main()
