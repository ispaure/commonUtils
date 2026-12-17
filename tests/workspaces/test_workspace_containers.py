"""Container ownership, policy boundaries and reversible transfers with real Qt."""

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
from unittest.mock import Mock, patch
from shiboken6 import isValid
from commonUtils.tests.qt_test_case import QtTestCase
from commonUtils.ui import pyside as qt
from commonUtils.ui.workspaces.workspace import Workspace
from commonUtils.ui.workspaces.workspace_policy import WorkspacePolicy
from commonUtils.ui.workspaces.tab_metrics import PRIMARY_TABS
from commonUtils.ui.workspaces.workspace_drag import tab_mime


class View(qt.QWidget):
    title_changed = qt.Signal(str)
    def __init__(self, state):
        super().__init__()
        self.state = state
        self.view_title = str(state or 'Untitled')
        self.workspace_controls = qt.QHBoxLayout(self)
        self.workspace_controls.addStretch()
    def prepare_close(self):
        return True


class ContainerTests(QtTestCase):
    def setUp(self):
        self.app = qt.QApplication.instance() or qt.QApplication([])
        self.hosts = []

    def create(self, *, browser=False, group='test'):
        policy = WorkspacePolicy(allow_last_tab_detach=not browser,
                                 show_single_tab_in_main=not browser,
                                 show_single_tab_in_detached=False,
                                 detached_title='Files: {title}' if browser else 'Documents: {title}')
        host = qt.QMainWindow()
        self.hosts.append(host)
        workspace = Workspace(View, host, policy=policy, keep_one_tab=browser, dock_group=group)
        host.setCentralWidget(workspace)
        host.resize(900, 650); host.show()
        return workspace

    def settle(self):
        for _ in range(5):
            self.app.processEvents()
        self.app.sendPostedEvents(None, qt.QEvent.Type.DeferredDelete)

    def assert_owner(self, dock, owner):
        self.assertIs(dock.workspace, owner)
        self.assertIs(dock.parentWidget(), owner)
        self.assertEqual(sum(dock in workspace.docks for workspace in
                             [owner.main_workspace, *(w.workspace for w in owner.main_workspace.detached_windows)]), 1)

    def test_large_strips_reconcile_after_transfer_and_recreated_bars(self):
        from commonUtils.ui.workspaces.native_tabs import dock_map, dock_tabs, native_bars

        for count in (20, 50):
            with self.subTest(count=count):
                workspace = self.create(group=f'large-{count}')
                workspace.set_empty_content('Choose a resource')
                self.assertEqual(workspace.empty_content.text(), 'Choose a resource')
                for index in range(count):
                    workspace.add_view(f'Workspace entry {index}')
                self.settle()
                destination = workspace.create_detached_window()
                destination.resize(700, 500)
                destination.show()
                docks = list(workspace.docks)
                self.assertTrue(destination.workspace.adopt_group(docks[:3]))
                self.assertFalse(workspace.activate_tab(docks[1]))
                self.assertTrue(destination.workspace.activate_tab(docks[1]))
                self.assertIs(destination.workspace.active_view, docks[1].widget())

                for width in (750, 600, 900):
                    workspace.window().resize(width, 650)
                    self.settle()
                    for owner, expected in ((workspace, count - 3), (destination.workspace, 3)):
                        bar = next(bar for bar in native_bars(owner) if bar.count() == expected)
                        tabs = dock_tabs(bar, dock_map(owner.docks))
                        self.assertEqual(set(tabs), set(owner.docks))
                        buttons = [bar.tabButton(i, qt.QTabBar.ButtonPosition.RightSide) for i in range(expected)]
                        self.assertEqual(len(set(buttons)), expected)
                        self.assertEqual([button.dock for button in buttons], list(tabs))
                        self.assertTrue(bar.workspace_plus.isVisible())

                self.assertTrue(destination.workspace.request_window_close())
                self.settle()
                self.assertNotIn(destination, workspace.detached_windows)

    def test_preview_switch_ignores_destroyed_native_strip(self):
        from commonUtils.ui.workspaces.drops import DropCoordinator, DropTarget

        source = self.create()
        destination = self.create()
        bar = qt.QTabBar(source)
        bar.addTab('Resource')
        bar.resize(200, 32)
        bar.show()
        insertion = DropTarget(source, None, 'tabs', None, (bar, 0, True))
        edge = DropTarget(destination, None, 'left', qt.QRect(10, 10, 30, 30))
        try:
            DropCoordinator(source).preview(insertion)
            bar.deleteLater()
            self.settle()
            self.assertFalse(isValid(bar))
            DropCoordinator(destination).preview(edge)
            self.assertTrue(destination._drop_preview.isVisible())
            DropCoordinator.clear()
            self.assertTrue(destination._drop_preview.isHidden())
        finally:
            DropCoordinator.clear()

    def test_destination_hosts_resolve_creation_scope_and_close_callbacks_independently(self):
        from contextlib import contextmanager
        from commonUtils.ui.document_host import (register_document_host, current_document_host,
            show_document, document_is_open, host_keeps_document, document_creation_scope, close_document)
        class Host(qt.QWidget):
            closing = False
            def __init__(self):
                super().__init__()
                self.records = {}
                self.finished = []
                self.scoped = []
            def present(self, document):
                self.records[document] = {'closed': False}
                document.setParent(self)
                document.show()
            def document_close_finished(self, document, accepted):
                self.finished.append((document, accepted))
            @contextmanager
            def creation_scope(self, document):
                self.scoped.append(document)
                yield
        ordinary, libraries = Host(), Host()
        ordinary.show(); libraries.show()
        register_document_host(ordinary)
        register_document_host(libraries, destination='library')
        document = qt.QWidget(); document.document_destination = 'library'
        try:
            show_document(document)
            self.assertIs(current_document_host(document), libraries)
            self.assertNotIn(document, ordinary.records)
            self.assertTrue(document_is_open(document))
            self.assertTrue(host_keeps_document(document))
            with document_creation_scope(document):
                pass
            self.assertEqual(libraries.scoped, [document])
            self.assertIsNone(current_document_host(destination='missing'))
            self.assertTrue(close_document(document))
            self.assertEqual(libraries.finished, [(document, True)])
            self.assertEqual(ordinary.finished, [])
        finally:
            ordinary.close(); libraries.close()
            ordinary.deleteLater(); libraries.deleteLater()

    def test_browser_single_tab_cannot_detach_or_move_and_header_has_no_row(self):
        source = self.create(browser=True)
        source.add_view('first'); dock = source.active_dock
        self.settle()
        self.assertEqual(dock.tab_header.height(), 0)
        self.assertEqual(dock.tab_header.sizeHint().height(), 0)
        self.assertEqual(dock.widget().y(), 0)
        self.assertTrue(dock.local_new_button.isVisible())
        self.assertIsNone(source.detach_active())
        target = self.create(browser=True)
        self.assertFalse(target.adopt(dock))
        self.assert_owner(dock, source)
        point = source.mapToGlobal(source.rect().center())
        source.begin_window_drag(dock, point, point)
        self.assertIsNone(source._window_drag)

    def test_detached_browser_plus_is_local_and_headers_adapt(self):
        main = self.create(browser=True)
        main.add_view('main'); main.add_view('floating')
        window = main.detach_active(); detached = window.workspace
        self.settle(); dock = detached.active_dock
        self.assertEqual(len(main.docks), 1)
        self.assertEqual(dock.tab_header.height(), 0)
        self.assertEqual(dock.widget().y(), 0)
        self.assertTrue(detached.can_move_tab(dock))
        self.assertTrue(dock.return_button.isVisible())
        dock.local_new_button.click(); self.settle()
        self.assertEqual(len(main.docks), 1)
        self.assertEqual(len(detached.docks), 2)
        bar = next(bar for bar in detached.findChildren(qt.QTabBar) if bar.parent() is detached and bar.count() == 2)
        self.assertTrue(bar.isVisible())
        self.assertEqual(detached.active_dock.widget().y(), 0)
        self.assertIsNot(detached.active_dock, dock)
        detached.close_active(); self.settle()
        self.assertEqual(detached.docks, [dock])
        self.assertEqual(dock.tab_header.height(), 0)
        self.assertTrue(dock.local_new_button.isVisible())
        if isValid(bar):
            self.assertEqual(bar.height(), 0)
        self.assertEqual(window.windowTitle(), 'Files: floating')
        window.close(); self.settle()
        self.assertEqual(len(main.docks), 1)
        self.assertEqual(main.active_view.state, 'main')
        self.assertEqual(main.detached_windows, [])
        self.assertFalse(isValid(window))

    def test_collapsed_headers_hide_their_buttons_and_restore_on_single_tab(self):
        main = self.create(browser=True)
        main.add_view('first')
        self.settle()
        first = main.active_dock
        self.assertEqual(first.tab_header.height(), 0)
        self.assertTrue(first.tab_header.new_button.isHidden())
        self.assertTrue(first.local_new_button.isVisible())
        main.add_view('second')
        self.settle()
        for dock in main.docks:
            self.assertEqual(dock.tab_header.height(), 0)
            self.assertTrue(dock.tab_header.new_button.isHidden())
            self.assertTrue(dock.tab_header.close_button.isHidden())
        bar = next(bar for bar in main.findChildren(qt.QTabBar) if bar.parent() is main and bar.count() == 2)
        self.assertTrue(bar.workspace_plus.isVisible())
        main.close_active()
        self.settle()
        self.assertTrue(first.tab_header.new_button.isHidden())
        self.assertTrue(first.local_new_button.isVisible())
        if isValid(bar):
            self.assertTrue(bar.workspace_plus.isHidden())

    def test_full_single_header_restores_buttons_after_group_collapses(self):
        main = self.create()
        main.add_view('first')
        self.settle()
        first = main.active_dock
        self.assertTrue(first.tab_header.new_button.isVisible())
        main.add_view('second')
        self.settle()
        self.assertTrue(first.tab_header.new_button.isHidden())
        main.close_active()
        self.settle()
        self.assertTrue(first.tab_header.new_button.isVisible())
        first.tab_header.new_button.click()
        self.settle()
        self.assertEqual(len(main.docks), 2)

    def test_native_window_drop_returns_last_browser_tab(self):
        from commonUtils.ui.workspaces.workspace_drag import NativeWindowDrag
        main = self.create(browser=True)
        main.add_view('main'); main.add_view('detached')
        window = main.detach_active(); self.settle()
        dock = window.workspace.active_dock
        point = main.mapToGlobal(main.rect().center())
        drag = NativeWindowDrag(window, window.geometry())
        window._native_drag = drag
        drag.move(point)
        drag.finish(point)
        self.assert_owner(dock, main)
        self.settle()
        self.assertFalse(isValid(window))

    def test_window_close_closes_all_local_tabs_and_preserves_other_windows(self):
        for browser in (False, True):
            with self.subTest(browser=browser):
                main = self.create(browser=browser)
                main.add_view('main'); attached = main.active_dock
                main.add_view('other window'); other = main.detach_active()
                main.add_view('closing window'); window = main.detach_active()
                window.workspace.add_view('second tab')
                views = [dock.widget() for dock in window.workspace.docks]
                with patch.object(views[0], 'prepare_close', return_value=True) as first, \
                     patch.object(views[1], 'prepare_close', return_value=True) as second:
                    self.assertTrue(window.close())
                    first.assert_called_once(); second.assert_called_once()
                self.settle()
                self.assertFalse(isValid(window))
                self.assertEqual(main.docks, [attached])
                self.assertEqual(main.detached_windows, [other])
                self.assertEqual(other.workspace.active_view.state, 'other window')

    def test_window_close_veto_keeps_tab_detached_and_can_be_retried(self):
        main = self.create(browser=True)
        main.add_view('main'); main.add_view('veto')
        window = main.detach_active(); workspace = window.workspace
        dock = workspace.active_dock
        with patch.object(dock.widget(), 'prepare_close', return_value=False):
            self.assertFalse(window.close()); self.settle()
            self.assertTrue(window.isVisible())
            self.assert_owner(dock, workspace)
            self.assertFalse(workspace.keep_one_tab)
            self.assertFalse(workspace._closing)
        self.assertTrue(window.close()); self.settle()
        self.assertFalse(isValid(window))
        self.assertEqual(len(main.docks), 1)

    def test_detached_final_browser_tab_action_disposes_only_its_window(self):
        main = self.create(browser=True)
        main.add_view('main')
        original = main.active_dock
        for _ in range(3):
            main.add_view('detached')
            window = main.detach_active()
            dock = window.workspace.active_dock
            self.assertTrue(window.workspace.can_close_tab(dock))
            self.assertFalse(original.close())
            window.workspace.close_active()
            self.settle()
            self.assertFalse(isValid(window))
            self.assertFalse(isValid(dock))
            self.assertEqual(main.docks, [original])

    def test_placement_capacity_and_detached_policy(self):
        from dataclasses import replace
        main = self.create()
        main.policy = replace(main.policy, max_groups=1, placements=('tabs', 'left'),
                              minimum_detached_tabs=1, header_height=42)
        first = main.add_view('first')
        dock = main.active_dock
        main.header_presentation.refresh()
        self.assertEqual(dock.tab_header.height(), 42)
        main.add_view('second')
        peer = main.active_dock
        self.assertFalse(main.adopt(peer, placement='left', anchor=dock))
        self.assertFalse(main.adopt(peer, placement='right', anchor=dock))
        window = main.detach_active()
        self.assertIs(window.workspace.active_dock, peer)
        self.assertFalse(peer.close())
        self.assertFalse(window.dock_to_main())
        self.assertTrue(window.close())
        self.settle()
        main.policy = replace(main.policy, allow_detach=False)
        self.assertIsNone(main.detach_dock(dock))
        self.assertIs(main.active_view, first)

    def test_pending_preflight_and_idle_commit_are_idempotent(self):
        from commonUtils.ui.document_host import CloseOutcome
        main = self.create()
        view = main.add_view('worker')
        window = main.detach_active()
        workspace = window.workspace
        dock = workspace.active_dock
        decision = Mock(return_value=CloseOutcome.PENDING)
        finish = Mock(return_value=CloseOutcome.ACCEPTED)
        view.preflight_close = decision
        view.commit_close = finish
        self.assertFalse(dock.close())
        self.assertFalse(dock.close())
        decision.assert_called_once()
        self.assert_owner(dock, workspace)
        finish.assert_not_called()
        decision.return_value = CloseOutcome.ACCEPTED
        workspace._retry_view_close(dock)
        self.settle()
        finish.assert_called_once()
        self.assertFalse(isValid(dock))
        self.assertFalse(isValid(window))

    def test_window_close_waits_for_retiring_worker_before_deleting_container(self):
        main = self.create(browser=True)
        main.add_view('main'); main.add_view('busy')
        window = main.detach_active(); workspace = window.workspace
        dock = workspace.active_dock; view = dock.widget(); view.can_retire = True
        with patch.object(view, 'prepare_close', return_value=False):
            self.assertFalse(window.close()); self.settle()
            self.assertEqual(workspace.docks, [])
            self.assertEqual(workspace._retiring, [dock])
            self.assertTrue(isValid(window))
            self.assertEqual(len(main.docks), 1)
        workspace._retry_view_close(dock); self.settle()
        self.assertFalse(isValid(window))
        self.assertEqual(main.detached_windows, [])

    def test_native_cancel_restores_destination_and_window_geometry(self):
        from commonUtils.ui.workspaces.workspace_drag import NativeWindowDrag
        main = self.create(); main.add_view('detached')
        window = main.detach_active(); self.settle()
        restored = []
        main.drop_reveal = lambda: lambda: restored.append(True)
        geometry = window.geometry()
        drag = NativeWindowDrag(window, geometry)
        window._native_drag = drag
        drag.move(main.mapToGlobal(main.rect().center()))
        window.move(window.pos() + qt.QPoint(60, 60))
        escape = qt.QKeyEvent(qt.QEvent.Type.KeyPress, qt.Qt.Key.Key_Escape, qt.Qt.KeyboardModifier.NoModifier)
        qt.QApplication.sendEvent(window, escape)
        self.assertIsNone(window._native_drag)
        self.assertEqual(restored, [True])
        self.assertEqual(window.geometry(), geometry)
        self.assertEqual(len(window.workspace.docks), 1)

    def test_title_bar_command_returns_whole_container(self):
        main = self.create(browser=True)
        main.add_view('main'); main.add_view('detached')
        window = main.detach_active()
        window.workspace.add_view('another')
        self.assertTrue(window.dock_to_main())
        self.assertEqual(len(main.docks), 3)
        self.assertEqual(window.workspace.docks, [])

    def test_window_transaction_rolls_back_reparent_and_completed_layout(self):
        from commonUtils.ui.workspaces import workspace_layout
        main = self.create()
        main.add_view('home')
        main.add_view('detached')
        window = main.detach_active()
        source = window.workspace
        for title in ('middle', 'last'):
            source.add_view(title)
        first, middle, last = source.docks
        self.assertTrue(source.adopt(last, placement='right', anchor=first))
        window.activateWindow()
        field = qt.QLineEdit(last.widget())
        field.show()
        field.setFocus()
        self.settle()
        self.assertIs(self.app.focusWidget(), field)
        snapshots = [(list(owner.docks), owner.active_dock) for owner in (source, main)]
        views = [dock.widget() for dock in source.docks]
        signals = []
        for dock in source.docks:
            dock.owner_changed.connect(signals.append)
        for owner in (source, main):
            owner.active_changed.connect(signals.append)
            owner.tabs_changed.connect(lambda: signals.append('tabs'))
        take = main._take_dock
        def reject_second(origin, dock):
            take(origin, dock)
            if dock is middle:
                raise RuntimeError('injected after second reparent')
        apply = workspace_layout.apply_layout
        def reject_layout(owner, tree):
            apply(owner, tree)
            raise RuntimeError('injected after layout')
        for injection in (patch.object(main, '_take_dock', reject_second),
                          patch.object(workspace_layout, 'apply_layout', reject_layout)):
            with injection:
                self.assertFalse(window.dock_to_main())
            self.settle()
            for owner, (order, active) in zip((source, main), snapshots):
                self.assertEqual(owner.docks, order)
                self.assertIs(owner.active_dock, active)
                for dock in order:
                    self.assert_owner(dock, owner)
            self.assertEqual([dock.widget() for dock in source.docks], views)
            self.assertEqual(source.tabifiedDockWidgets(first), [middle])
            self.assertLess(middle.geometry().right(), last.geometry().left())
            self.assertIs(self.app.focusWidget(), field)
            self.assertTrue(window.isVisible())
            self.assertEqual(signals, [])
        self.assertTrue(window.dock_to_main())
        self.settle()
        self.assertIs(main.active_dock, last)
        self.assertIs(self.app.focusWidget(), field)
        self.assertFalse(isValid(window))
        home = snapshots[1][0][0]
        self.assertEqual(set(main.tabifiedDockWidgets(last)), {home})
        self.assertEqual(main.tabifiedDockWidgets(first), [middle])
        self.assertLess(middle.geometry().right(), last.geometry().left())

    def test_moving_one_split_group_preserves_its_selected_tab(self):
        source, target = self.create(), self.create()
        for name in ('first', 'selected', 'other pane'):
            source.add_view(name)
        first, selected, other = source.docks
        self.assertTrue(source.adopt(other, anchor=first, placement='right'))
        selected.raise_()
        other.raise_()
        source._activate(other)
        self.settle()
        self.assertIs(source.active_dock, other)
        self.assertTrue(target.adopt_group((first, selected)))
        self.settle()
        self.assertIs(target.active_dock, selected)
        self.assertEqual(target.tabifiedDockWidgets(selected), [first])
        self.assertIs(source.active_dock, other)

    def test_group_preflight_and_explicit_native_tab_slot(self):
        from dataclasses import replace
        from commonUtils.ui.workspaces.workspace_drag import NativeWindowDrag
        main = self.create(browser=True)
        for title in ('home', 'anchor', 'end', 'moving'):
            main.add_view(title)
        window = main.detach_active()
        source = window.workspace
        source.add_view('companion')
        self.settle()
        moving, companion = source.docks
        self.assertFalse(source.adopt_group(main.docks))  # browser keeps one main tab
        incompatible = self.create(group='other')
        self.assertFalse(incompatible.adopt_group(source.docks))
        incompatible.window().hide()
        main.policy = replace(main.policy, max_tabs=4)
        self.assertFalse(window.dock_to_main())
        self.assertEqual(source.docks, [moving, companion])
        main.policy = replace(main.policy, max_tabs=5)
        home, anchor, end = main.docks
        bar = next(bar for bar in main.findChildren(qt.QTabBar) if bar.count() == 3)
        point = bar.mapToGlobal(bar.tabRect(1).center() - qt.QPoint(4, 0))
        drag = NativeWindowDrag(window, window.geometry())
        window._native_drag = drag
        committed_orders = []
        main.tabs_changed.connect(lambda: committed_orders.append(tuple(main.docks)))
        drag.finish(point)
        self.settle()
        bar = next(bar for bar in main.findChildren(qt.QTabBar) if bar.count() == 5)
        self.assertEqual([main._tab_dock(bar, i) for i in range(5)],
                         [home, moving, companion, anchor, end])
        self.assertEqual(committed_orders[0], (home, moving, companion, anchor, end))
        self.assertIs(main.active_dock, companion)
        self.assertFalse(isValid(window))

    def test_overlapping_targets_follow_the_visible_window(self):
        from commonUtils.ui.workspaces.drops import DropCoordinator
        source = self.create()
        source.add_view('moving')
        lower, upper = self.create(), self.create()
        for owner in (lower, upper):
            owner.window().move(100, 100)
            owner.add_view('target')
        point = upper.mapToGlobal(upper.rect().center())
        resolver = DropCoordinator(source)
        # The offscreen Qt backend cannot raise native windows. Hiding and
        # showing the upper window supplies a real hit test on both backends.
        for show_upper in (True, False, True):
            upper.window().setVisible(show_upper)
            self.settle()
            target = resolver.resolve(source.active_dock, point, (lower, upper))
            self.assertIs(target.workspace, upper if show_upper else lower)
        if self.app.platformName() == 'cocoa':
            for front in (lower, upper):
                front.window().raise_()
                front.window().activateWindow()
                self.settle()
                self.assertIs(resolver.resolve(source.active_dock, point, (lower, upper)).workspace, front)
        upper.dock_group = 'incompatible'
        self.assertIsNone(resolver.resolve(source.active_dock, point, (lower, upper)))

    def test_last_main_document_detaches_and_returns_through_visible_control(self):
        main = self.create(); original = main.add_view('original'); dock = main.active_dock
        self.settle(); self.assertEqual(dock.tab_header.height(), PRIMARY_TABS.height_for(dock.tab_header))
        window = main.detach_active(); self.settle()
        self.assertEqual(main.docks, [])
        self.assertTrue(main.empty_new_button.isVisible())
        self.assertEqual(dock.tab_header.height(), 0)
        self.assertTrue(dock.return_button.isVisible())
        self.assert_owner(dock, window.workspace)
        dock.return_button.click(); self.settle()
        self.assert_owner(dock, main)
        self.assertIs(dock.widget(), original)
        self.assertTrue(isValid(original))
        self.assertFalse(isValid(window))
        self.assertEqual(dock.tab_header.height(), PRIMARY_TABS.height_for(dock.tab_header))

    def test_titles_selection_and_renames_are_local_to_each_window(self):
        main = self.create()
        main.add_view('main'); main.add_view('first')
        window = main.detach_active(); detached = window.workspace
        second = detached.add_view('second'); self.settle()
        self.assertEqual(window.windowTitle(), 'Documents: second')
        second.title_changed.emit('edited *'); self.settle()
        self.assertEqual(window.windowTitle(), 'Documents: edited *')
        first = detached.docks[0]; first.raise_(); detached._activate(first); self.settle()
        self.assertEqual(window.windowTitle(), 'Documents: first')
        self.assertEqual(main.active_view.state, 'main')

    def test_cancelled_window_drag_restores_layout_and_owner(self):
        main = self.create(); main.add_view('first'); dock = main.active_dock
        main.add_view('second'); active = main.active_dock; self.settle()
        point = dock.tab_header.mapToGlobal(qt.QPoint(40, 15))
        main.begin_window_drag(dock, point + qt.QPoint(50, 50), point)
        main._window_drag.finish(point, cancel=True); self.settle()
        self.assert_owner(dock, main)
        self.assertFalse(dock.isFloating())
        self.assertIn(active, main.tabifiedDockWidgets(dock))
        self.assertIs(main.active_dock, active)
        self.assertEqual(main.detached_windows, [])

    def test_incompatible_target_and_cancelled_mime_drag_preserve_ownership(self):
        source = self.create(group='source'); source.add_view('original'); dock = source.active_dock
        target = self.create(group='other'); self.settle()
        self.assertFalse(target.adopt(dock))
        with patch('commonUtils.ui.workspaces.workspace_drag.qt.QDrag') as drag:
            drag.return_value.exec.return_value = qt.Qt.DropAction.IgnoreAction
            source.drag_tab(dock)
        self.assert_owner(dock, source)
        self.assertFalse(dock.isFloating())
        mime = tab_mime(dock)
        event = qt.QDropEvent(qt.QPointF(20,20), qt.Qt.DropAction.MoveAction, mime,
                             qt.Qt.MouseButton.LeftButton, qt.Qt.KeyboardModifier.NoModifier)
        self.assertFalse(target.handle_tab_drop(target, event))
        self.assert_owner(dock, source)

    def test_transfer_failure_rolls_back_source_and_does_not_close_content(self):
        source = self.create(); view = source.add_view('original'); dock = source.active_dock
        source.add_view('neighbor'); self.settle()
        target = self.create()
        original_add = target.addDockWidget
        def reject(area, candidate):
            if candidate is dock:
                raise RuntimeError('Rejected destination')
            return original_add(area, candidate)
        with patch.object(target, 'addDockWidget', side_effect=reject):
            self.assertFalse(target.adopt(dock))
        self.settle()
        self.assert_owner(dock, source)
        self.assertIs(dock.widget(), view)
        self.assertTrue(isValid(view))
        self.assertEqual(target.docks, [])
        self.assertEqual(len(source.docks), 2)

    def test_repeated_detach_return_leaves_no_windows_or_duplicate_tabs(self):
        main = self.create(); view = main.add_view('original'); dock = main.active_dock
        for _ in range(5):
            window = main.detach_active(); self.settle()
            self.assertIs(window.workspace.active_view, view)
            window.workspace.reattach_active(); self.settle()
            self.assert_owner(dock, main)
            self.assertEqual(main.docks, [dock])
            self.assertEqual(main.detached_windows, [])
            self.assertTrue(isValid(view))

    def test_failed_transfer_after_arrangement_preserves_order_selection_and_owner_signals(self):
        for failure in ('arrange', 'registration'):
            with self.subTest(failure=failure):
                source = self.create()
                for name in ('first', 'moving', 'last'):
                    source.add_view(name)
                dock = source.docks[1]
                target = self.create()
                target.add_view('target first')
                target.add_view('target last')
                self.settle()
                source._activate(dock)
                source_order, target_order = list(source.docks), list(target.docks)
                source_active, target_active = source.active_dock, target.active_dock
                owners = []
                dock.owner_changed.connect(owners.append)
                arrange = target.arrange

                def reject(*args, **kwargs):
                    arrange(*args, **kwargs)
                    if failure == 'registration':
                        target.docks.remove(dock)
                    else:
                        raise RuntimeError('Rejected after arrangement')

                with patch.object(target, 'arrange', side_effect=reject):
                    self.assertFalse(target.adopt(dock))
                self.settle()
                self.assertEqual(source.docks, source_order)
                self.assertEqual(target.docks, target_order)
                self.assertIs(source.active_dock, source_active)
                self.assertIs(target.active_dock, target_active)
                self.assert_owner(dock, source)
                self.assertTrue(isValid(dock.widget()))
                self.assertEqual(owners, [])
                self.assertFalse(source._transferring)
                self.assertFalse(target._transferring)

    def test_direct_mainwindow_views_keep_menus_in_detached_container(self):
        for platform in ('darwin', 'win32', 'linux'):
            with self.subTest(platform=platform), patch('commonUtils.ui.workspaces.workspace_menus.sys.platform', platform):
                host = qt.QMainWindow(); self.hosts.append(host)
                workspace = Workspace(lambda unused: qt.QMainWindow(), host, policy=WorkspacePolicy())
                host.setCentralWidget(workspace); host.show()
                view = workspace.add_view(); view.menuBar().addMenu('Tools')
                # Menus can be built after add_view; activation must still route them.
                window = workspace.detach_active(); self.settle()
                self.assertEqual([action.text() for action in window.menuBar().actions()], ['Tools'])
                window.dock_to_main(); self.settle()
                self.assertIs(workspace.active_view, view)
                if platform != 'darwin':
                    self.assertTrue(view.menuBar().isVisible())

    def test_hidden_main_workspace_does_not_replace_active_host_menus(self):
        from commonUtils.ui.workspaces.workspace_menus import sync_native_menus
        with patch('commonUtils.ui.workspaces.workspace_menus.sys.platform', 'darwin'):
            host = qt.QMainWindow(); self.hosts.append(host)
            host.menuBar().addMenu('Host')
            workspace = Workspace(lambda unused: qt.QMainWindow(), host, policy=WorkspacePolicy())
            host.setCentralWidget(workspace); host.show()
            first = workspace.add_view(); first.menuBar().addMenu('File')
            sync_native_menus(host, first)
            self.assertEqual([action.text() for action in host.menuBar().actions()], ['File'])
            workspace.hide()
            workspace.add_view()
            self.assertEqual([action.text() for action in host.menuBar().actions()], ['File'])


if __name__ == '__main__':
    unittest.main()
