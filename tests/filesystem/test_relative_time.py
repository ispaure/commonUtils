"""Human-readable relative times for recent items."""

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
import time
import unittest

from commonUtils.filesystem.objects import format_relative_time


class RelativeTimeTests(unittest.TestCase):
    def test_recent_times_count_whole_units_and_older_times_show_a_date(self):
        now = 1_000_000_000
        self.assertEqual(format_relative_time(now - 30, now=now), 'Just now')
        self.assertEqual(format_relative_time(now + 30, now=now), 'Just now')
        self.assertEqual(format_relative_time(now - 120, now=now), '2 minutes ago')
        self.assertEqual(format_relative_time(now - 3600, now=now), '1 hour ago')
        self.assertEqual(format_relative_time(now - 86400 * 3, now=now), '3 days ago')
        self.assertEqual(format_relative_time(now - 86400 * 14, now=now), '2 weeks ago')
        old = now - 86400 * 60
        self.assertEqual(format_relative_time(old, now=now), time.strftime('%b %d, %Y', time.localtime(old)))


if __name__ == '__main__':
    unittest.main()
