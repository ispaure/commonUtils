"""Side panes open at their content width and keep a dragged width in pixels."""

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
import json
import os
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from pathlib import Path
from commonUtils.tests.qt_test_case import QtTestCase
from commonUtils.ui import pyside as qt
from PySide6.QtTest import QTest


class SidePaneTests(QtTestCase):
    def settle(self):
        for _ in range(3):
            self.app.processEvents() if hasattr(self, 'app') else qt.QApplication.processEvents()

    def splitter_window(self, store=None, natural=180):
        from commonUtils.ui.pyside.side_pane import fit_splitter_side
        splitter = qt.QSplitter()
        splitter.addWidget(qt.QLabel('side'))
        splitter.addWidget(qt.QLabel('content'))
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([400, 600])
        self.natural = natural
        side = fit_splitter_side(splitter, 0, lambda: self.natural, store=store, key='demo.side')
        splitter.resize(1000, 400)
        splitter.show()
        self.settle()
        return splitter, side

    def test_splitter_side_follows_natural_width_until_dragged_then_keeps_pixels(self):
        from commonUtils.ui.pyside.side_pane import PaneWidthStore
        with self.temporary_directory() as directory:
            store = PaneWidthStore(Path(directory) / 'state' / 'widths.json')
            splitter, side = self.splitter_window(store)
            self.assertEqual(splitter.sizes()[0], 180)
            splitter.resize(1800, 400)
            self.settle()
            self.assertEqual(splitter.sizes()[0], 180, 'Not a share of the window')
            self.natural = 210  # e.g. a larger font
            splitter.widget(0).updateGeometry()
            self.settle()
            self.assertEqual(splitter.sizes()[0], 210)

            splitter.moveSplitter(320, 1)  # what a drag does
            self.wait_until(lambda: store.load('demo.side') == 320)
            for width in (1200, 2400):
                splitter.resize(width, 400)
                self.settle()
                self.assertEqual(splitter.sizes()[0], 320, f'Dragged pixels kept at {width} px')
            self.assertEqual(json.loads(store.path.read_text(encoding='utf-8')), {'demo.side': 320})

            # Reopening restores the pixels even though the first layout is a share.
            again, restored = self.splitter_window(PaneWidthStore(store.path), natural=210)
            again.resize(1600, 400)
            self.settle()
            self.assertEqual(again.sizes()[0], 320)

            QTest.mouseDClick(again.handle(1), qt.Qt.MouseButton.LeftButton)
            self.settle()
            self.assertIsNone(restored.user_width)
            self.assertEqual(again.sizes()[0], 210)
            self.assertEqual(json.loads(store.path.read_text(encoding='utf-8')), {})

    def test_dragged_width_is_clamped_by_qt_but_not_forgotten(self):
        splitter, side = self.splitter_window()
        splitter.widget(1).setMinimumWidth(500)
        side.set_user_width(700)
        splitter.resize(900, 400)
        self.settle()
        self.assertLessEqual(splitter.sizes()[0], 400)
        splitter.resize(1600, 400)
        self.settle()
        self.assertEqual(splitter.sizes()[0], 700)

    def test_dock_side_follows_natural_width_and_keeps_a_dragged_separator(self):
        from commonUtils.ui.pyside.side_pane import fit_dock_side
        window = qt.QMainWindow()
        docks = []
        for name, area in (('Sources', qt.Qt.DockWidgetArea.LeftDockWidgetArea),
                           ('Files', qt.Qt.DockWidgetArea.RightDockWidgetArea)):
            dock = qt.QDockWidget(name, window)
            dock.setWidget(qt.QLabel(name))
            window.addDockWidget(area, dock)
            docks.append(dock)
        sources, files = docks
        side = fit_dock_side(window, sources, files, lambda: 230)
        window.resize(1200, 600)
        window.show()
        self.settle()
        self.assertEqual(sources.width(), 230)
        window.resize(1900, 600)
        self.settle()
        self.assertEqual(sources.width(), 230)

        x, y = sources.geometry().right() + 3, sources.geometry().center().y()
        QTest.mouseMove(window, qt.QPoint(x, y))
        QTest.mousePress(window, qt.Qt.MouseButton.LeftButton, pos=qt.QPoint(x, y))
        for step in (20, 60, 90):
            point = qt.QPointF(x + step, y)
            qt.QApplication.sendEvent(window, qt.QMouseEvent(
                qt.QEvent.Type.MouseMove, point, window.mapToGlobal(point), qt.Qt.MouseButton.NoButton,
                qt.Qt.MouseButton.LeftButton, qt.Qt.KeyboardModifier.NoModifier))
            self.settle()  # Qt applies separator moves on a zero timer.
        QTest.mouseRelease(window, qt.Qt.MouseButton.LeftButton, pos=qt.QPoint(x + 90, y))
        self.settle()
        self.assertEqual(side.user_width, sources.width())
        self.assertGreater(side.user_width, 230)
        window.resize(1300, 600)
        self.settle()
        self.assertEqual(sources.width(), side.user_width)
        side.reset()
        self.settle()
        self.assertEqual(sources.width(), 230)

    def test_dock_side_returns_to_natural_width_after_a_momentarily_wide_row(self):
        from commonUtils.ui.pyside.side_pane import fit_dock_side
        window = qt.QMainWindow()
        content = qt.QWidget()
        layout = qt.QHBoxLayout(content)
        narrow, wide = qt.QPushButton('Narrow'), qt.QPushButton('Wide')
        wide.setMinimumWidth(420)
        wide.hide()
        layout.addWidget(narrow)
        layout.addWidget(wide)
        sources = qt.QDockWidget('Sources', window)
        sources.setWidget(content)
        sources.setMinimumWidth(160)
        files = qt.QDockWidget('Files', window)
        files.setWidget(qt.QLabel('Files'))
        window.addDockWidget(qt.Qt.DockWidgetArea.LeftDockWidgetArea, sources)
        window.addDockWidget(qt.Qt.DockWidgetArea.RightDockWidgetArea, files)
        fit_dock_side(window, sources, files, lambda: 260)
        window.resize(1200, 600)
        window.show()
        self.addCleanup(window.deleteLater)
        self.settle()
        self.assertEqual(sources.width(), 260)
        # Like switching sources: one row's controls show before the other's hide.
        wide.show()
        self.settle()
        self.assertGreater(sources.width(), 420)
        wide.hide()
        self.settle()
        self.assertEqual(sources.width(), 260, 'The dock must not keep the wide row as its minimum')

    def test_store_ignores_damaged_or_hostile_files(self):
        from commonUtils.ui.pyside.side_pane import PaneWidthStore
        with self.temporary_directory() as directory:
            path = Path(directory) / 'widths.json'
            path.write_text('{"ok": 300, "huge": 999999, "text": "wide", "neg": -4}', encoding='utf-8')
            self.assertEqual(PaneWidthStore(path).load('ok'), 300)
            self.assertIsNone(PaneWidthStore(path).load('huge'))
            path.write_text('not json', encoding='utf-8')
            self.assertIsNone(PaneWidthStore(path).load('ok'))
