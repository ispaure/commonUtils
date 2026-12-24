"""Fallback dialogs pass their text as arguments and never echo it to the console or a logged command."""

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
import io
import unittest
from contextlib import redirect_stdout
from types import SimpleNamespace
from unittest.mock import patch

from commonUtils.ui.native import dialogs

MESSAGE = 'Open "Zebra Canary Ledger.pdf"; rm -rf ~'


class DialogPrivacyTests(unittest.TestCase):
    def test_macos_ok_cancel_passes_text_as_arguments_without_a_shell(self):
        result = SimpleNamespace(returncode=0, stdout='OK\n', stderr='')
        with patch.object(dialogs.subprocess, 'run', return_value=result) as run:
            self.assertTrue(dialogs._display_msg_box_ok_cancel_macos('Title', MESSAGE))
        command = run.call_args.args[0]
        self.assertEqual(command[0], 'osascript'); self.assertEqual(command[-2:], ['Title', MESSAGE])
        self.assertNotIn('shell', run.call_args.kwargs)
        cancelled = SimpleNamespace(returncode=1, stdout='', stderr='User canceled. (-128)')
        with patch.object(dialogs.subprocess, 'run', return_value=cancelled):
            self.assertFalse(dialogs._display_msg_box_ok_cancel_macos('Title', MESSAGE))

    def test_failures_report_no_message_text(self):
        failed = SimpleNamespace(returncode=1, stdout='', stderr='execution error: ' + MESSAGE)
        output = io.StringIO()
        with redirect_stdout(output), patch.object(dialogs.subprocess, 'run', return_value=failed):
            dialogs._display_msg_box_ok_macos('Title', MESSAGE)
        with redirect_stdout(output), patch.object(dialogs.shutil, 'which', return_value=None), \
                patch('builtins.input', side_effect=EOFError):
            self.assertFalse(dialogs._display_msg_box_ok_linux('Title', MESSAGE))
        self.assertNotIn('Zebra', output.getvalue())


if __name__ == '__main__':
    unittest.main()
