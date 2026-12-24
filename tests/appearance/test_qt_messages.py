"""Known-harmless Qt font warnings are dropped; every other Qt message still reaches the log."""

# AUTHORSHIP INFORMATION

__author__ = "Marc-André Voyer"
__copyright__ = "Copyright (C) 2026, Marc-André Voyer"
__license__ = "MIT License"
__maintainer__ = "Marc-André Voyer"
__email__ = "marcandre.voyer@gmail.com"
__status__ = "Production"

import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from commonUtils.testing.stages import TestStage
from commonUtils.ui import pyside as qt
from commonUtils.ui.pyside import qt_messages

TEST_STAGE = TestStage.REGRESSION


class QtMessageTests(unittest.TestCase):
    def test_only_the_bearings_warning_is_dropped(self):
        previous = Mock()
        with patch.object(qt_messages, '_installed', None), \
                patch.object(qt_messages._api, 'qInstallMessageHandler', return_value=previous) as install:
            handler = qt_messages.install_quiet_qt_messages()
            self.assertIs(qt_messages.install_quiet_qt_messages(), handler, 'Installed once')
        install.assert_called_once_with(handler)
        warning = qt.QtMsgType.QtWarningMsg
        handler(warning, None, 'Failed to compute left/right minimum bearings for "GB18030 Bitmap"')
        previous.assert_not_called()
        handler(warning, None, 'Some other warning')
        handler(qt.QtMsgType.QtCriticalMsg, None, 'Failed to compute left/right minimum bearings for "X"')
        self.assertEqual([call.args[2] for call in previous.call_args_list],
                         ['Some other warning', 'Failed to compute left/right minimum bearings for "X"'])

    def test_web_page_console_messages_are_dropped(self):
        previous = Mock()
        with patch.object(qt_messages, '_installed', None), \
                patch.object(qt_messages._api, 'qInstallMessageHandler', return_value=previous):
            handler = qt_messages.install_quiet_qt_messages()
        handler(qt.QtMsgType.QtInfoMsg, SimpleNamespace(category='js'), 'Uncaught Error: Zebra Canary Ledger.pdf')
        previous.assert_not_called()
        handler(qt.QtMsgType.QtWarningMsg, SimpleNamespace(category='qt.qpa'), 'Ordinary')
        previous.assert_called_once()

    def test_other_qt_messages_are_scrubbed_and_withheld_while_protected(self):
        from commonUtils.runtime.diagnostics import privacy
        previous = Mock()
        with patch.object(qt_messages, '_installed', None), \
                patch.object(qt_messages._api, 'qInstallMessageHandler', return_value=previous):
            handler = qt_messages.install_quiet_qt_messages()
        privacy.private_values.add('Zebra Canary Ledger'); self.addCleanup(privacy.private_values.clear)
        image = SimpleNamespace(category='qt.gui.imageio')
        handler(qt.QtMsgType.QtWarningMsg, image, 'QImageReader: cannot read /Vault/Zebra Canary Ledger.png')
        self.assertNotIn('Zebra', previous.call_args.args[2])
        privacy.protect(True); self.addCleanup(privacy.protect, False)
        handler(qt.QtMsgType.QtWarningMsg, image, 'QFile::open: /Vault/Unregistered Page.png')
        self.assertEqual(previous.call_args.args[2], 'qt.gui.imageio: ' + privacy.WITHHELD)


if __name__ == '__main__':
    unittest.main()
