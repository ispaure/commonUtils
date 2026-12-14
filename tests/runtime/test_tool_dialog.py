"""Tool dialogs disable their form during background work and cancel before closing."""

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
from threading import Event
import time
from unittest.mock import patch

from commonUtils.tests.qt_test_case import QtTestCase
from commonUtils.ui import pyside as qt
from commonUtils.ui.tasks.tool_dialog import ToolDialog, coerce_initial_path


class _Dialog(ToolDialog):
    def __init__(self, work):
        super().__init__('Tidy folder', 'Remove empty folders.', 'Tidy', destructive=True)
        self.work = work
        self.folder = self._add_directory_field('Folder', coerce_initial_path(None))
        self.results = []

    def _execute(self):
        if self._require_directory(self.folder) is None or not self._confirm():
            return
        self._run_background(self.work, self.results.append)


class ToolDialogTests(QtTestCase):
    def setUp(self):
        self.app = qt.QApplication.instance() or qt.QApplication([])

    def wait(self, dialog):
        deadline = time.monotonic() + 5
        while dialog.busy:
            self.assertLess(time.monotonic(), deadline)
            self.app.processEvents()
            time.sleep(.005)
        self.app.processEvents()

    def test_background_work_disables_form_and_cancel_requests_cancellation_first(self):
        entered, release = Event(), Event()

        def work(report, cancelled):
            entered.set()
            release.wait(5)
            return 'done' if not cancelled() else 'stopped'
        dialog = _Dialog(work)
        self.addCleanup(dialog.deleteLater)
        with patch('commonUtils.ui.display_msg_box_ok') as message:
            dialog.action_button.click()
        message.assert_called_once()
        dialog.folder.setText('/tmp')
        with patch('commonUtils.ui.display_msg_box_ok_cancel', return_value=True) as confirm:
            dialog.action_button.click()
        confirm.assert_called_once()
        self.assertTrue(entered.wait(2))
        self.assertFalse(dialog.folder.parentWidget().isEnabled())
        self.assertFalse(dialog.action_button.isEnabled())
        dialog.reject()
        self.assertFalse(dialog.cancel_button.isEnabled())
        release.set()
        self.wait(dialog)
        self.assertEqual(dialog.results, ['stopped'])
        self.assertTrue(dialog.folder.parentWidget().isEnabled())
        self.assertEqual(dialog.cancel_button.text(), 'Close')
