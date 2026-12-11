"""Slate scroll bars: drawn by the style, overlaid when the OS prefers it."""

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
from unittest.mock import patch
from commonUtils.tests.qt_test_case import QtTestCase
from commonUtils.ui import pyside as qt
from commonUtils.ui.appearance import scrollbars
from commonUtils.ui.appearance.theme import apply_theme


class ScrollBarTests(QtTestCase):
    def setUp(self):
        self.app = qt.QApplication.instance() or qt.QApplication([])
        with patch.object(scrollbars, 'overlay_preferred', return_value=False):
            apply_theme(self.app, mode='light')
        self.preference = self.app._commonutils_scroll_bars
        self.addCleanup(self.preference.set_overlay, False)
        self.view = qt.QListWidget()
        self.view.addItems([f'Row {index}' for index in range(80)])
        self.view.resize(240, 200)
        self.view.move(600, 600)  # Away from the offscreen pointer at the origin.
        self.view.show()
        self.addCleanup(self.view.deleteLater)
        self.pump(0.1)

    def pump(self, seconds):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            self.app.processEvents()
            time.sleep(0.005)

    def test_bars_are_style_drawn_so_qss_does_not_disable_overlay(self):
        self.assertNotIn('QScrollBar', self.app.styleSheet())
        self.assertIs(self.app._commonutils_scroll_bars.style, self.preference.style)

    def test_overlay_returns_bar_space_and_fades_on_scroll(self):
        bar = self.view.verticalScrollBar()
        permanent = self.view.viewport().width()
        self.preference.set_overlay(True)
        self.pump(0.05)
        self.assertEqual(self.view.viewport().width(), permanent + scrollbars.EXTENT)
        self.assertEqual(bar._overlay_opacity, 0.0)
        bar.setValue(10)
        self.pump(scrollbars.FADE_MS / 1000 + 0.1)
        self.assertEqual(bar._overlay_opacity, 1.0)
        self.pump(scrollbars.HIDE_DELAY_MS / 1000 + scrollbars.FADE_MS / 1000 + 0.2)
        self.assertEqual(bar._overlay_opacity, 0.0)
        self.preference.set_overlay(False)
        self.pump(0.05)
        self.assertEqual(self.view.viewport().width(), permanent)

    def test_slider_tracks_value_without_arrow_buttons(self):
        bar = self.view.verticalScrollBar()
        option = qt.QStyleOptionSlider()
        bar.initStyleOption(option)
        style = self.preference.style
        Sub = qt.QStyle.SubControl
        self.assertTrue(style.subControlRect(qt.QStyle.ComplexControl.CC_ScrollBar, option, Sub.SC_ScrollBarAddLine, bar).isNull())
        top = style.subControlRect(qt.QStyle.ComplexControl.CC_ScrollBar, option, Sub.SC_ScrollBarSlider, bar)
        bar.setValue(bar.maximum())
        bar.initStyleOption(option)
        bottom = style.subControlRect(qt.QStyle.ComplexControl.CC_ScrollBar, option, Sub.SC_ScrollBarSlider, bar)
        self.assertEqual(top.top(), 0)
        self.assertEqual(bottom.bottom(), bar.height() - 1)
        self.assertGreaterEqual(top.height(), scrollbars.SLIDER_MIN)


if __name__ == '__main__':
    unittest.main()
