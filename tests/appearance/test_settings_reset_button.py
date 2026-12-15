"""The desktop ↶ reset-to-default button for instantly saved settings."""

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

from commonUtils.tests.qt_test_case import QtTestCase
from commonUtils.ui import pyside as qt
from commonUtils.ui.settings.forms import reset_button


class ResetButtonTests(QtTestCase):
    def test_shown_while_stored_and_keeps_its_space_when_hidden(self):
        qt.QApplication.instance() or qt.QApplication([])
        state = {'stored': False}
        errors = []
        button = reset_button('Seasonal snow', stored=lambda: state['stored'],
                              reset=lambda: state.update(stored=False), on_error=errors.append)
        self.assertFalse(button.isEnabled())
        self.assertIsNone(button.parentWidget(), 'a parentless button is never shown as a window')
        host = qt.QWidget()
        self.addCleanup(host.deleteLater)
        row = qt.QHBoxLayout(host)
        row.addWidget(button)
        button.refresh()
        self.assertTrue(button.isHidden())
        self.assertTrue(button.sizePolicy().retainSizeWhenHidden())
        state['stored'] = True
        button.refresh()
        self.assertFalse(button.isHidden())
        self.assertEqual(button.accessibleName(), 'Reset Seasonal snow to default')
        button.click()
        self.assertTrue(button.isHidden())
        failing = reset_button('Port', stored=lambda: True, reset=lambda: (_ for _ in ()).throw(OSError('Locked')),
                               on_error=errors.append)
        row.addWidget(failing)
        failing.click()
        self.assertEqual([str(error) for error in errors], ['Locked'])
