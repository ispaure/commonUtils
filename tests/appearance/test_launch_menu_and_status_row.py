"""Shared "+" launch menu, status row metrics and narrow list/detail sections."""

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
from unittest.mock import Mock
from commonUtils.tests.qt_test_case import QtTestCase
from commonUtils.ui import pyside as qt
from commonUtils.ui.appearance.status_line import (StatusBarRow, install_status_row, STATUS_ACTIVITY_SIZE,
                                                   STATUS_EDGE_INSET)
from commonUtils.ui.workspaces.launch_menu import LaunchItem, LaunchMenuSpec, build_launch_menu


class LaunchMenuTests(QtTestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = qt.QApplication.instance() or qt.QApplication([])

    def test_sections_follow_shared_order_and_pinned_entries_lead(self):
        opened = Mock()
        spec = LaunchMenuSpec('Library', open=Mock(), create=Mock(), recent=lambda: [
            LaunchItem('Old', opened, detail='/old'), LaunchItem('Pinned', Mock(), pinned=True),
            LaunchItem('Gone', Mock(), available=False)], actions=[('Manage…', Mock())])
        menu = build_launch_menu(spec)
        texts = [action.text() for action in menu.actions()]
        self.assertEqual(texts, ['Open Library…', 'New Library…', 'Recent', '★ Pinned', 'Old', 'Gone (missing)',
                                 '', 'Manage…'])
        self.assertFalse(menu.actions()[5].isEnabled())
        self.assertEqual(menu.actions()[4].toolTip(), '/old')
        menu.actions()[4].trigger()
        opened.assert_called_once_with()

    def test_clone_only_when_offered_and_long_lists_link_to_more(self):
        more = Mock()
        spec = LaunchMenuSpec('Repository', open=Mock(), create=Mock(), create_title='Init Repository…',
                              clone=Mock(), more=more,
                              recent=lambda: [LaunchItem(str(index), Mock()) for index in range(12)])
        menu = build_launch_menu(spec, limit=3)
        texts = [action.text() for action in menu.actions()]
        self.assertEqual(texts[:3], ['Open Repository…', 'Init Repository…', 'Clone Repository…'])
        self.assertEqual(texts[-1], 'More…')
        project = build_launch_menu(LaunchMenuSpec('Project', open=Mock(), recent=lambda: []))
        self.assertNotIn('Clone Project…', [action.text() for action in project.actions()])

    def test_empty_recent_list_says_so(self):
        menu = build_launch_menu(LaunchMenuSpec('Project', open=Mock(), recent=lambda: []))
        self.assertEqual(menu.actions()[-1].text(), 'No recent project yet')
        self.assertFalse(menu.actions()[-1].isEnabled())


class StatusRowTests(QtTestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = qt.QApplication.instance() or qt.QApplication([])

    def test_rows_in_different_windows_share_height_and_activity_inset(self):
        heights = []
        for _ in range(2):
            window = qt.QMainWindow()
            row = install_status_row(window)
            row.add_control(qt.QPushButton('Refresh index'))
            bar = row.add_activity(qt.QProgressBar())
            window.resize(600, 300)
            window.show(); self.app.processEvents()
            heights.append(window.statusBar().height())
            self.assertEqual((bar.width(), bar.height()), STATUS_ACTIVITY_SIZE)
            self.assertEqual(row.layout().itemAt(row.layout().count() - 1).widget(), bar)
            self.assertEqual(row.layout().contentsMargins().right(), STATUS_EDGE_INSET)
            self.assertEqual(window.statusBar().width(), window.width())
            window.close()
        self.assertEqual(heights[0], heights[1])

    def test_controls_stay_before_activity(self):
        row = StatusBarRow()
        bar = row.add_activity(qt.QProgressBar())
        button = row.add_control(qt.QPushButton('Details'))
        layout = row.layout()
        self.assertLess(layout.indexOf(button), layout.indexOf(bar))


class SelectionDetailsTests(QtTestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = qt.QApplication.instance() or qt.QApplication([])

    def test_narrow_panel_stacks_list_above_details_and_long_paths_do_not_widen_it(self):
        from commonUtils.ui.pyside.selection_details import SelectionDetails
        area = qt.resizable_scroll_area(horizontal_policy=qt.Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        def show(entry):
            details.details_layout.addWidget(qt.selectable_path('/a/' + 'long-segment' * 30))
            details.add_detail_action('Echo EPUBs to BOOX-SD', lambda: None)
        details = SelectionDetails('Calibre', show)
        details.set_entries(['Books'], label=str)
        area.setWidget(details)
        area.resize(300, 400)
        area.show(); self.app.processEvents()
        self.assertTrue(details.stacked)
        self.assertLessEqual(details.width(), area.viewport().width())
        area.resize(700, 400); self.app.processEvents()
        self.assertFalse(details.stacked)
        area.close()
