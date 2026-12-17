"""Reusable Qt dock-backed document tabs with cooperative view shutdown."""

# ----------------------------------------------------------------------------------------------------------------------
# AUTHORSHIP INFORMATION - THIS FILE BELONGS TO MARC-ANDRE VOYER HELPER FUNCTIONS CODEBASE

__author__ = 'Marc-André Voyer'
__copyright__ = 'Copyright (C) 2020-2026, Marc-André Voyer'
__license__ = "MIT License"
__maintainer__ = 'Marc-André Voyer'
__email__ = 'marcandre.voyer@gmail.com'
__status__ = 'Production'

# ----------------------------------------------------------------------------------------------------------------------

from .tab_commands import (CLOSE_GROUP, CLOSE_OTHERS, CLOSE_TAB, add_tab_action,
                           focus_tab_page, install_tab_cycling, leaves_tab_strip)
from .. import pyside as qt
from ..document_host import CloseOutcome, approved_close
from dataclasses import dataclass
from enum import Enum, auto
from itertools import count
from weakref import WeakSet
from shiboken6 import isValid
from .workspace_policy import WorkspacePolicy, header_visible
from .workspace_drag import WorkspaceDragMixin, register_dock
from .headers import _tab_button, DockTabHeader
from .tab_metrics import CONTROL_GAP, PRIMARY_TABS
from .native_tabs import contains_dock, dock_at, dock_id, dock_map, dock_tabs, has_unselected_dock, native_bars


_workspaces = WeakSet()
_stack_order = count(1)
_DOCK_AREAS = (qt.Qt.DockWidgetArea.LeftDockWidgetArea |
               qt.Qt.DockWidgetArea.RightDockWidgetArea |
               qt.Qt.DockWidgetArea.TopDockWidgetArea)


def tab_tooltip(view):
    """A view's tab hover detail: its own `workspace_tab_tooltip`, else a child's."""
    detail = view.property('workspace_tab_tooltip')
    if detail:
        return detail
    for child in view.findChildren(qt.QWidget):
        detail = child.property('workspace_tab_tooltip')
        if detail:
            return detail
    return None


class _ClosePhase(Enum):
    OPEN = auto()
    DECIDING = auto()
    WAITING_FOR_DECISION = auto()
    APPROVED = auto()
    LEGACY_READY = auto()
    LEGACY_STOPPING = auto()
    RETIRING = auto()
    COMPLETE = auto()


class WorkspaceDock(qt.QDockWidget):
    owner_changed = qt.Signal(object)

    @property
    def is_detached(self):
        return self.workspace.is_detached or self.isFloating()

    def setFloating(self, floating):
        # Opt-in containers also honor policy through the historical entry point.
        if self.workspace.policy is None:
            return super().setFloating(floating)
        if floating:
            return self.workspace.detach_dock(self)
        if self.workspace.is_detached:
            return self.workspace.main_workspace.adopt(self)
        return super().setFloating(False)

    def __init__(self, workspace, view, title):
        super().__init__(title, workspace)
        self.workspace = workspace
        self._close_phase = _ClosePhase.OPEN
        self.setWidget(view)
        view.installEventFilter(self)
        if view.property('workspace_show_icon'):
            self.setProperty('workspace_show_icon', True)
            self.setWindowIcon(view.windowIcon())
            view.windowIconChanged.connect(self.setWindowIcon)
            self.windowIconChanged.connect(lambda: self.workspace._schedule_tab_headers())
        # A floating tab is a document/tool window, never the application's quit owner.
        self.setAttribute(qt.Qt.WidgetAttribute.WA_QuitOnClose, False)
        self.setFeatures(qt.QDockWidget.DockWidgetFeature.DockWidgetClosable |
                         qt.QDockWidget.DockWidgetFeature.DockWidgetMovable |
                         qt.QDockWidget.DockWidgetFeature.DockWidgetFloatable)
        if workspace.policy is not None:
            self.setFeatures(self.features() & ~qt.QDockWidget.DockWidgetFeature.DockWidgetFloatable)
        self.setAllowedAreas(_DOCK_AREAS)
        self.setAttribute(qt.Qt.WidgetAttribute.WA_DeleteOnClose)
        self.tab_header = DockTabHeader(self)
        self.setTitleBarWidget(self.tab_header)
        self.topLevelChanged.connect(self._native_window)
        register_dock(self)
        self.setObjectName('workspace.tab.' + self.drag_id)
        self.setAcceptDrops(True)
        self.installEventFilter(workspace)
        view.setProperty('workspaceView', True)
        view.setAttribute(qt.Qt.WidgetAttribute.WA_StyledBackground, True)
        view.setStyleSheet(view.styleSheet() + '\nQWidget[workspaceView="true"] { border: 1px solid palette(mid); border-radius: 5px; }')

    def eventFilter(self, watched, event):
        if (event.type() == qt.QEvent.Type.DynamicPropertyChange
                and event.propertyName() == b'workspace_tab_dirty'):
            self.workspace._schedule_tab_headers()
            self.workspace.tabs_changed.emit()
        return super().eventFilter(watched, event)

    def _native_window(self, floating):
        if not floating:
            return
        # Qt defaults floating docks to tool palettes. A regular window gives
        # the window manager native borders, snapping and minimize/maximize.
        geometry = self.geometry()
        visible = self.isVisible()
        self.setWindowFlags(qt.Qt.WindowType.Window |
                            qt.Qt.WindowType.WindowTitleHint |
                            qt.Qt.WindowType.WindowSystemMenuHint |
                            qt.Qt.WindowType.WindowMinMaxButtonsHint |
                            qt.Qt.WindowType.WindowCloseButtonHint)
        self.setGeometry(geometry)
        if visible:
            self.show()
        if self.windowHandle() is not None:
            self.windowHandle().setTransientParent(None)

    def contextMenuEvent(self, event):
        self.workspace._activate(self)
        menu = qt.QMenu(self)
        self.workspace.populate_tab_menu(menu, self)
        menu.exec(event.globalPos())
        menu.deleteLater()

    @property
    def close_pending(self):
        return self._close_phase in (_ClosePhase.WAITING_FOR_DECISION, _ClosePhase.RETIRING)

    def preflight_close(self):
        """Resolve the view's save decision while its dock still belongs to this workspace."""
        revision = getattr(self.widget(), 'close_revision', None)
        if not self.approval_is_current():
            self.reopen()
        if self._close_phase is _ClosePhase.DECIDING:
            return CloseOutcome.PENDING
        if self._close_phase not in (_ClosePhase.OPEN, _ClosePhase.WAITING_FOR_DECISION):
            return CloseOutcome.ACCEPTED
        self._close_phase = _ClosePhase.DECIDING
        view = self.widget()
        try:
            if hasattr(view, 'preflight_close'):
                result = view.preflight_close()
                if result is CloseOutcome.ACCEPTED:
                    self._approved_revision = revision() if revision else None
                self._close_phase = {CloseOutcome.ACCEPTED: _ClosePhase.APPROVED,
                                     CloseOutcome.VETOED: _ClosePhase.OPEN,
                                     CloseOutcome.PENDING: _ClosePhase.WAITING_FOR_DECISION}[result]
                return result
            if getattr(view, 'close_in_background', False):
                self._approved_revision = revision() if revision else None
                self._close_phase = _ClosePhase.APPROVED
            elif getattr(view, 'prepare_close', lambda: True)():
                self._close_phase = _ClosePhase.LEGACY_READY
            elif getattr(view, 'can_retire', False) or getattr(view, 'closing', False):
                self._close_phase = _ClosePhase.LEGACY_STOPPING
            else:
                self._close_phase = _ClosePhase.OPEN
                return CloseOutcome.VETOED
            return CloseOutcome.ACCEPTED
        finally:
            if self._close_phase is _ClosePhase.DECIDING:
                self._close_phase = _ClosePhase.OPEN

    def approval_is_current(self):
        revision = getattr(self.widget(), 'close_revision', None)
        return self._close_phase is not _ClosePhase.APPROVED or revision is None or revision() == self._approved_revision

    def reopen(self):
        """Invalidate the old decision before reusing a dock for its document."""
        self._close_phase = _ClosePhase.OPEN
        self._approved_revision = None
        cancel = getattr(self.widget(), 'cancel_close_decision', None)
        if cancel:
            cancel()

    def cancel_close(self):
        if self._close_phase not in (_ClosePhase.RETIRING, _ClosePhase.COMPLETE):
            self.reopen()

    def commit_close(self, *, remove=True):
        view = self.widget()
        phase = self._close_phase
        background = self.workspace.policy is None or self.workspace.policy.close_strategy == 'view'
        if phase is _ClosePhase.APPROVED and remove and background and getattr(view, 'close_in_background', False):
            self._close_phase = _ClosePhase.RETIRING
            self.workspace.retire_view(self)
            qt.QTimer.singleShot(0, self, lambda: self.workspace._retry_view_close(self))
            return CloseOutcome.PENDING
        if phase in (_ClosePhase.LEGACY_READY, _ClosePhase.COMPLETE):
            result = CloseOutcome.ACCEPTED
        elif phase is _ClosePhase.LEGACY_STOPPING:
            result = CloseOutcome.PENDING
        elif phase in (_ClosePhase.APPROVED, _ClosePhase.RETIRING):
            with approved_close(view):
                if hasattr(view, 'commit_close'):
                    result = view.commit_close()
                else:
                    ready = getattr(view, 'prepare_close', lambda: True)()
                    result = CloseOutcome.ACCEPTED if ready else CloseOutcome.PENDING
        else:
            raise RuntimeError('A dock must pass preflight before close commits')
        if result is CloseOutcome.PENDING:
            self._close_phase = _ClosePhase.RETIRING
            if remove and background and getattr(view, 'can_retire', False):
                self.workspace.retire_view(self)
        elif result is CloseOutcome.VETOED:
            self.reopen()
        else:
            self._close_phase = _ClosePhase.COMPLETE
            if remove and not getattr(view, 'owns_dock_retirement', False):
                self.workspace.dispose_dock(self)
        return result

    def closeEvent(self, event):
        workspace = self.workspace
        if (workspace._in_close or self.close_pending or self not in workspace.docks
                or not workspace.can_close_tab(self)):
            event.ignore()
            return
        outcome = workspace.request_tab_close(self)
        # A hosted document can be reopened before its deferred retirement.
        event.setAccepted(outcome is CloseOutcome.ACCEPTED and self not in workspace.docks)


@dataclass(frozen=True)
class _WorkspaceSnapshot:
    docks: tuple
    active: WorkspaceDock | None
    state: qt.QByteArray
    compact_layout: object

    @classmethod
    def capture(cls, workspace):
        return cls(tuple(workspace.docks), workspace.active_dock, workspace.saveState(),
                   workspace._compact_layout)

    def restore(self, workspace):
        workspace.docks[:] = self.docks
        workspace._compact_layout = self.compact_layout
        workspace.restoreState(self.state)
        workspace.active_dock = self.active
        if self.active is not None:
            self.active.raise_()


class Workspace(WorkspaceDragMixin, qt.QMainWindow):
    """Views expose prepare_close() and idle; their application state stays in the view."""
    active_changed = qt.Signal(object)
    tabs_changed = qt.Signal()

    def __init__(self, factory, parent=None, *, allow_new_tabs=True, dock_group='browser', keep_one_tab=False,
                 policy=None, main_workspace=None, new_view=None, setup_container=None):
        super().__init__(parent)
        self.setWindowFlags(qt.Qt.WindowType.Widget)
        self.factory = factory
        self.policy = policy
        self.main_workspace = main_workspace or self
        self.is_detached = main_workspace is not None
        self.drop_reveal = None
        self.new_view = new_view
        self.setup_container = setup_container
        self.detached_windows = []
        self._transferring = False
        self.allow_new_tabs = allow_new_tabs and (policy is None or policy.allow_new_tabs)
        self.keep_one_tab = (keep_one_tab or bool(policy and policy.minimum_main_tabs)) and not self.is_detached
        self.dock_group = dock_group
        self.docks = []
        self._compact_layout = None
        self._retiring = []
        self.setAcceptDrops(True)
        self._drag_press = None
        self._drop_preview = qt.QRubberBand(qt.QRubberBand.Shape.Rectangle, self)
        self.active_dock = None
        self._closing = self._in_close = False
        self._close_target = None
        self._deferred_idle = set()
        self._idle_dock = None
        self.close_veto = False
        self._window_drag = None
        from .presentation import WorkspaceHeaderPresentation
        self.header_presentation = WorkspaceHeaderPresentation(self)
        self._drop_target = qt.QDockWidget('Return a detached tab', self)
        self._drop_target.setObjectName('workspace.emptyDropTarget')
        self._drop_target.setFeatures(qt.QDockWidget.DockWidgetFeature.NoDockWidgetFeatures)
        self._drop_target.toggleViewAction().setVisible(False)
        self._drop_target.setAllowedAreas(_DOCK_AREAS)
        empty_header = qt.QWidget(self._drop_target)
        empty_layout = qt.QHBoxLayout(empty_header)
        empty_layout.setContentsMargins(PRIMARY_TABS.padding, 0, CONTROL_GAP, 0)
        empty_layout.addStretch()
        self.empty_new_button = _tab_button('new', 'New tab', empty_header, lambda: self.request_new_view())
        self.empty_new_button.setVisible(self.allow_new_tabs)
        empty_layout.addWidget(self.empty_new_button)
        empty_header.setFixedHeight(PRIMARY_TABS.height_for(empty_header))
        self._drop_target.setTitleBarWidget(empty_header)
        hint = qt.QLabel('Open a tab with +, or drop a detached tab here to return it to this window.')
        hint.setWordWrap(True)
        hint.setAlignment(qt.Qt.AlignmentFlag.AlignCenter)
        hint.setForegroundRole(qt.QPalette.ColorRole.PlaceholderText)
        hint.setMinimumSize(200, 150)
        hint.setAccessibleName('Empty workspace docking area')
        self._drop_target.setWidget(hint)
        _workspaces.add(self)
        self.setDockOptions(qt.QMainWindow.DockOption.AllowTabbedDocks |
                            qt.QMainWindow.DockOption.AllowNestedDocks |
                            qt.QMainWindow.DockOption.AnimatedDocks)
        qt.QApplication.instance().focusChanged.connect(self._focus_changed)
        self.setTabPosition(qt.Qt.DockWidgetArea.AllDockWidgetAreas, qt.QTabWidget.TabPosition.North)
        self.new_action = qt.QAction('New Tab', self)
        self.new_action.triggered.connect(lambda: self.request_new_view())
        self.addAction(self.new_action)
        self.new_action.setShortcut(qt.QKeySequence(qt.QKeySequence.StandardKey.AddTab))
        self.new_action.setShortcutContext(qt.Qt.ShortcutContext.WidgetWithChildrenShortcut)
        self.new_action.setEnabled(self.allow_new_tabs)
        self.close_container_shortcut = True
        self.close_action = qt.QAction(CLOSE_TAB, self)
        self.close_action.triggered.connect(self.close_active)
        self.addAction(self.close_action)
        self.close_action.setShortcut(qt.QKeySequence(qt.QKeySequence.StandardKey.Close))
        self.close_action.setShortcutContext(qt.Qt.ShortcutContext.WidgetWithChildrenShortcut)
        install_tab_cycling(self, self._cycle_primary_tabs)
        # Retain programmatic actions and layout operations without a button row.
        self.reattach_action = qt.QAction('Reattach', self)
        self.reattach_action.triggered.connect(self.reattach_active)
        self.installEventFilter(self)
        self.active_changed.connect(self._sync_document_menus)
        self._update_drop_target()

    def _sync_document_menus(self, view):
        # Adoption activates the first tab before its new container is shown.
        if self.isVisible() or self.is_detached:
            from .workspace_menus import sync_native_menus
            sync_native_menus(self.window(), view if isinstance(view, qt.QMainWindow) else getattr(view, 'document', None))

    def _schedule_tab_headers(self):
        if not self.header_presentation.pending:
            self.header_presentation.pending = True
            qt.QTimer.singleShot(0, self, self.header_presentation.refresh)

    def _tab_dock(self, bar, index):
        return dock_at(bar, index, dock_map(self.docks))


    def _tab_order_changed(self, bar):
        if self._transferring:
            return
        if self._sync_tab_order(bar):
            self._schedule_tab_headers()
            self.tabs_changed.emit()

    def _sync_tab_order(self, bar, tabs=None):
        if tabs is None:
            tabs = dock_tabs(bar, dock_map(self.docks))
        group = [dock for dock in tabs if dock is not None]
        members = set(group)
        positions = [index for index, dock in enumerate(self.docks) if dock in members]
        changed = any(self.docks[index] is not dock for index, dock in zip(positions, group))
        for index, dock in zip(positions, group):
            self.docks[index] = dock
        return changed

    def _sync_layout_order(self):
        identities = dock_map(self.docks)
        for bar in native_bars(self):
            self._sync_tab_order(bar, dock_tabs(bar, identities))

    def showEvent(self, event):
        super().showEvent(event)
        if self.policy and self.policy.split_pane_width:
            self._schedule_tab_headers()
        host = self.window()
        if host is not self:
            host.installEventFilter(self)
        if not hasattr(host, "_workspace_stack_rank"):
            host._workspace_stack_rank = next(_stack_order)

    def eventFilter(self, watched, event):
        if (event.type() in (qt.QEvent.Type.Show, qt.QEvent.Type.WindowActivate, qt.QEvent.Type.ZOrderChange)
                and watched is self.window()):
            watched._workspace_stack_rank = next(_stack_order)
        if isinstance(watched, WorkspaceDock) and self.handle_tab_drop(watched, event):
            return True
        if watched is self or isinstance(watched, qt.QTabBar) and watched.parent() is self:
            if event.type() in (qt.QEvent.Type.Resize, qt.QEvent.Type.LayoutRequest, qt.QEvent.Type.FontChange):
                self._schedule_tab_headers()
            if isinstance(watched, qt.QTabBar) and event.type() == qt.QEvent.Type.ContextMenu:
                dock = self._tab_dock(watched, watched.tabAt(event.pos()))
                if dock:
                    event.accept()
                    menu = qt.QMenu(watched)
                    self.populate_tab_menu(menu, dock)
                    menu.exec(event.globalPos())
                    if isValid(menu):
                        menu.deleteLater()
                    return True
            if isinstance(watched, qt.QTabBar) and event.type() == qt.QEvent.Type.ToolTip:
                dock = self._tab_dock(watched, watched.tabAt(event.pos()))
                detail = tab_tooltip(dock.widget()) if dock and dock.widget() else None
                if dock and dock.windowTitle():
                    title = dock.windowTitle()
                    qt.QToolTip.showText(event.globalPos(), f'{title}\n{detail}' if detail else title, watched)
                    return True
            if isinstance(watched, qt.QTabBar):
                if event.type() == qt.QEvent.Type.MouseButtonPress and event.button() == qt.Qt.MouseButton.LeftButton:
                    point = event.position().toPoint()
                    index = watched.tabAt(point)
                    dock = self._tab_dock(watched, index)
                    self._drag_press = (watched, point, dock)
                    if dock is not None and index == watched.currentIndex():
                        self._activate(dock)
                elif event.type() in (qt.QEvent.Type.MouseButtonRelease, qt.QEvent.Type.Hide,
                                       qt.QEvent.Type.UngrabMouse):
                    self._drag_press = None
                elif event.type() == qt.QEvent.Type.MouseMove and self._drag_press:
                    bar, start, dock = self._drag_press
                    point = event.position().toPoint()
                    if (dock and event.buttons() & qt.Qt.MouseButton.LeftButton
                            and (point - start).manhattanLength() >= qt.QApplication.startDragDistance()
                            and leaves_tab_strip(bar, point)):
                        self._drag_press = None
                        self.begin_window_drag(dock, event.globalPosition().toPoint(), bar.mapToGlobal(start))
                        return True
        return super().eventFilter(watched, event)

    def _hide_drop_target(self):
        self._drop_target.hide()
        self.removeDockWidget(self._drop_target)

    def _update_drop_target(self):
        """Give Qt a full-size native docking anchor when all real views are floating.

        Run after native docking completes: changing dock layout inside Qt's
        topLevelChanged signal would disturb an in-progress native drop.
        """
        floating = [dock for dock in self.all_docks if dock.is_detached] if self.policy is not None else [dock for dock in self.docks if dock.isFloating()]
        self._schedule_tab_headers()
        self.reattach_action.setEnabled(bool(floating) and not self._closing)
        if self._closing or any(not dock.isFloating() for dock in self.docks):
            self._hide_drop_target()
        else:
            self.addDockWidget(qt.Qt.DockWidgetArea.LeftDockWidgetArea, self._drop_target)
            self._drop_target.show()

    def _docking_changed(self, floating):
        qt.QTimer.singleShot(0, self, self._update_drop_target)

    def _dock_location_changed(self, dock, area):
        if area == qt.Qt.DockWidgetArea.TopDockWidgetArea:
            # Wait for Qt to finish its native drop before changing the layout.
            qt.QTimer.singleShot(0, dock, lambda: dock.workspace._finish_top_docking(dock))

    def _finish_top_docking(self, dock):
        if (self._closing or dock not in self.docks or dock.isFloating()
                or self.dockWidgetArea(dock) != qt.Qt.DockWidgetArea.TopDockWidgetArea):
            return
        anchor = self._docked_anchor(excluding=dock)
        if anchor and self.dockWidgetArea(anchor) == qt.Qt.DockWidgetArea.TopDockWidgetArea:
            # A whole tab group may arrive together. Move its anchor too, so
            # tabifying cannot put the returning dock back into the top area.
            self.addDockWidget(qt.Qt.DockWidgetArea.LeftDockWidgetArea, anchor)
        return self.adopt(dock)

    def _docked_anchor(self, excluding=None):
        if self.active_dock is not excluding and self.active_dock and not self.active_dock.isFloating():
            return self.active_dock
        return next((dock for dock in self.docks if dock is not excluding and not dock.isFloating()), None)

    @property
    def closing(self):
        """Whether this workspace has entered window shutdown."""
        return self._closing

    @property
    def empty_content(self):
        """The widget shown at the workspace's empty docking target."""
        return self._drop_target.widget()

    def set_empty_content(self, content):
        """Set the empty-state message or install an owned widget in its place."""
        old = self.empty_content
        if isinstance(content, str):
            if isinstance(old, qt.QLabel):
                old.setText(content)
                return
            content = qt.QLabel(content)
            content.setWordWrap(True)
            content.setAlignment(qt.Qt.AlignmentFlag.AlignCenter)
        if content is old:
            return
        self._drop_target.setWidget(content)
        if old is not None:
            old.deleteLater()

    def activate_tab(self, dock):
        """Select a local dock and publish its active view, without taking window focus."""
        if (self.closing or self._transferring or not isValid(dock) or dock not in self.docks):
            return False
        dock.raise_()
        self._activate(dock)
        return self.active_dock is dock

    @property
    def active_view(self):
        return self.active_dock.widget() if self.active_dock else None

    @property
    def all_docks(self):
        main = self.main_workspace
        return list(main.docks) + [dock for window in main.detached_windows
                                   if isValid(window) for dock in window.workspace.docks]

    def request_new_view(self):
        if (not self.allow_new_tabs or self._closing or self._close_target is not None
                or self.policy and self.policy.max_tabs is not None and len(self.docks) >= self.policy.max_tabs):
            return None
        return self.new_view(self) if self.new_view is not None else self.add_view()


    def tab_group(self, dock):
        if dock not in self.docks or dock.isFloating():
            return [dock] if dock in self.docks else []
        members = {dock, *self.tabifiedDockWidgets(dock)}
        return [item for item in self.docks if item in members]

    def _cycle_primary_tabs(self, focused, step, *, preview=False):
        bar = focused if isinstance(focused, qt.QTabBar) and focused.parent() is self else None
        dock = next((item for item in self.docks if item is focused or item.isAncestorOf(focused)), None)
        if bar is None and dock is not None:
            identity = dock_id(dock)
            bar = next((candidate for candidate in native_bars(self)
                        if candidate.count() > 1 and candidate.isVisible()
                        and contains_dock(candidate, identity)), None)
        if bar is None or bar.count() < 2 or self._window_drag is not None or self._closing:
            return False
        if not preview:
            index = (bar.currentIndex() + step) % bar.count()
            target = self._tab_dock(bar, index)
            bar.setCurrentIndex(index)
            if target is not None:
                target.raise_()
                self._activate(target)
                if focused is not bar:
                    focus_tab_page(target.widget(), qt.Qt.FocusReason.OtherFocusReason)
        return True

    def _close_menu_tabs(self, dock, *, keep_clicked):
        if not isValid(dock):
            return
        owner = dock.workspace
        for item in owner.tab_group(dock):
            if keep_clicked and item is dock:
                continue
            if not isValid(item) or item.workspace is not owner:
                break
            if owner.request_tab_close(item) is not CloseOutcome.ACCEPTED:
                break

    def populate_tab_menu(self, menu, dock):
        live = lambda: isValid(dock) and dock in dock.workspace.docks
        add_tab_action(menu, CLOSE_TAB, lambda: live() and dock.close(), enabled=self.can_close_tab(dock))
        group = self.tab_group(dock)
        if len(group) > 1:
            add_tab_action(menu, CLOSE_OTHERS, lambda: live() and self._close_menu_tabs(dock, keep_clicked=True))
            minimum = int(self.keep_one_tab)
            if self.policy is not None:
                minimum = max(minimum, self.policy.minimum_detached_tabs if self.is_detached
                              else self.policy.minimum_main_tabs)
            if sum(not item.isFloating() and item not in group for item in self.docks) >= minimum:
                add_tab_action(menu, CLOSE_GROUP, lambda: live() and self._close_menu_tabs(dock, keep_clicked=False))
        if self.policy is not None:
            if self.is_detached:
                add_tab_action(menu, 'Dock to Main Window',
                               lambda: live() and dock.workspace.is_detached and dock.workspace.return_to_main(dock),
                               enabled=self.can_move_tab(dock))
            else:
                add_tab_action(menu, 'Detach Tab',
                               lambda: live() and not dock.workspace.is_detached and dock.workspace.detach_dock(dock),
                               enabled=self.can_move_tab(dock))
            anchors = []
            for other in self.docks:
                if other not in group and not other.isFloating() and not any(
                        other in self.tab_group(anchor) for anchor in anchors):
                    anchors.append(other)
            if anchors and self.can_move_tab(dock, destination=self) and self.allows_placement((dock,), 'tabs'):
                destinations = menu.addMenu('Move to Group')
                for anchor in anchors:
                    add_tab_action(destinations, anchor.windowTitle(), lambda anchor=anchor:
                                   live() and isValid(anchor) and anchor.workspace is dock.workspace
                                   and dock.workspace.can_move_tab(dock, destination=dock.workspace)
                                   and dock.workspace.adopt(dock, anchor=anchor))
            if len(group) > 1 and self.can_move_tab(dock, destination=self):
                for side in ('left', 'right'):
                    anchor = next(item for item in group if item is not dock)
                    if self.allows_placement((dock,), side, anchor):
                        add_tab_action(menu, f'Split {side.title()}', lambda side=side:
                                       live() and isValid(anchor) and anchor.workspace is dock.workspace
                                       and dock.workspace.can_move_tab(dock, destination=dock.workspace)
                                       and dock.workspace.adopt(dock, placement=side, anchor=anchor))
        extra = getattr(dock.widget(), 'workspace_tab_actions', None)
        if extra is not None:
            for label, callback in extra():
                add_tab_action(menu, label, lambda callback=callback: live() and callback())

    def can_move_tab(self, dock, *, destination=None):
        if self._closing or self._in_close or self._close_target is not None or dock not in self.docks or dock.close_pending:
            return False
        if destination is self:
            return True
        if self.policy is None:
            return True
        if not self.policy.allow_detach and not self.is_detached:
            return False
        minimum = self.policy.minimum_detached_tabs if self.is_detached else self.policy.minimum_main_tabs
        return len(self.docks) > minimum and (self.is_detached or self.policy.allow_last_tab_detach or len(self.docks) > 1)

    def toggle_detach(self, dock):
        if self.policy is None:
            dock.setFloating(not dock.isFloating())
            dock.show()
        elif self.is_detached:
            self.return_to_main(dock)
        else:
            self.detach_dock(dock)

    def detach_dock(self, dock):
        if not self.can_move_tab(dock):
            return None
        if self.policy is None:
            dock.setFloating(True)
            dock.show()
            return dock
        window = self.create_detached_window()
        if not window.workspace.adopt(dock):
            window.deleteLater()
            return None
        window.show()
        window.raise_()
        window.update_title()
        return window

    def create_detached_window(self):
        """Create and register a window using the main host's factory and policy."""
        from .workspace_window import WorkspaceWindow
        main = self.main_workspace
        window = WorkspaceWindow(main)
        main.detached_windows.append(window)
        window.destroyed.connect(lambda: main.detached_windows.remove(window)
                                 if window in main.detached_windows else None)
        return window

    def _cleanup_empty_container(self):
        if self.is_detached and not self.docks and not self._retiring and not self._transferring:
            qt.QTimer.singleShot(0, self, self._close_empty_container)

    def _close_empty_container(self):
        if not self.docks and not self._retiring and not self._transferring:
            self.window().close()

    def add_view(self, argument=None):
        if self._closing or self._in_close or self._close_target is not None or (self.policy and self.policy.max_tabs is not None
                             and len(self.docks) >= self.policy.max_tabs):
            return None
        view = self.factory(argument)
        if view is None:
            return None
        dock = WorkspaceDock(self, view, getattr(view, 'view_title', 'View'))
        previous = self._docked_anchor()
        self._hide_drop_target()
        self.docks.append(dock)
        self.addDockWidget(qt.Qt.DockWidgetArea.LeftDockWidgetArea, dock)
        if previous:
            self.tabifyDockWidget(previous, dock)
        dock.topLevelChanged.connect(lambda floating: dock.workspace._docking_changed(floating))
        dock.dockLocationChanged.connect(lambda area: dock.workspace._dock_location_changed(dock, area))
        dock.visibilityChanged.connect(lambda visible: dock.workspace._activate(dock) if visible else None)
        dock.windowTitleChanged.connect(lambda _: dock.workspace.tabs_changed.emit())
        dock.windowTitleChanged.connect(lambda _: dock.workspace._schedule_tab_headers())
        signal = getattr(view, 'title_changed', None)
        if signal is not None:
            signal.connect(dock.setWindowTitle)
        signal = getattr(view, 'idle', None)
        if signal is not None:
            signal.connect(lambda: dock.workspace._retry_view_close(dock))
        dock.show()
        dock.raise_()
        self._activate(dock)
        if self._compact_layout is not None:
            from .workspace_layout import remember_join
            remember_join(self, (dock,), previous, selected=dock)
        self._update_drop_target()
        self.tabs_changed.emit()
        return view

    @property
    def transferring(self):
        return self._transferring

    def _activate(self, dock):
        if self._transferring:
            return
        if dock in self.docks and dock is not self.active_dock:
            # Repolishing can emit visibility/focus changes for an obscured dock.
            # Qt's selected native tab remains the authority for that group.
            if not dock.isFloating():
                identity = dock_id(dock)
                for bar in native_bars(self):
                    if has_unselected_dock(bar, identity):
                        return
            self.active_dock = dock
            self._schedule_tab_headers()
            self.active_changed.emit(dock.widget())

    def _focus_changed(self, old, current):
        widget = current
        while widget is not None and widget is not self:
            if isinstance(widget, WorkspaceDock) and widget.workspace is self:
                self._activate(widget)
                return
            if isinstance(widget, qt.QTabBar) and widget.parentWidget() is self:
                self._activate(self._tab_dock(widget, widget.currentIndex()))
                return
            widget = widget.parentWidget()

    def detach_active(self):
        if self.active_dock:
            return self.detach_dock(self.active_dock)

    def reattach_active(self):
        if self.policy is not None:
            dock = self.active_dock if self.is_detached else next(
                (item for item in reversed(self.all_docks) if item.workspace is not self), None)
        else:
            dock = self.active_dock if self.active_dock and self.active_dock.isFloating() else next(
                (item for item in reversed(self.docks) if item.isFloating()), None)
        if dock:
            self.return_to_main(dock)

    def arrange(self, dock, placement, anchor=None):
        if dock is None or dock not in self.docks or not self.allows_placement((dock,), placement, anchor):
            return
        other = anchor if anchor is not dock else None
        other = other or self._docked_anchor(excluding=dock)
        self._hide_drop_target()
        qt.QDockWidget.setFloating(dock, False)
        if other is None:
            self.addDockWidget(qt.Qt.DockWidgetArea.LeftDockWidgetArea, dock)
        elif placement == 'tabs':
            # Newer Qt preserves an existing native tab group when asked to
            # tabify one of its members elsewhere. Detach just the moving dock
            # first so the requested anchor determines its destination.
            self.removeDockWidget(dock)
            self.tabifyDockWidget(other, dock)
        else:
            from .workspace_layout import split_at
            transferring = self._transferring
            self._transferring = True
            try:
                split_at(self, dock, other, placement)
            finally:
                self._transferring = transferring
        dock.show()
        dock.raise_()
        self._activate(dock)

    def adopt(self, dock, *, force=False, placement='tabs', anchor=None, before=None):
        """Transfer an existing dock atomically; rollback restores its previous owner.

        force is reserved for explicit return/container close, so a last browser
        tab can return home without permitting its source to become orphaned.
        """
        if not isValid(dock):
            return False
        if dock.workspace is not self:
            return self.adopt_group((dock,), force=force, placement=placement, anchor=anchor, before=before)
        if (not isValid(self) or self._closing or self._in_close or self._close_target is not None
                or self._transferring or dock not in self.docks
                or not self.allows_placement((dock,), placement, anchor)
                or (anchor is not None and (anchor not in self.docks or anchor is dock or anchor.isFloating()))):
            return False
        snapshot = _WorkspaceSnapshot.capture(self)
        focus = qt.QApplication.focusWidget()
        self._transferring = True
        try:
            if before is None:
                self.arrange(dock, placement, anchor=anchor)
            else:
                from .workspace_layout import transfer_layout, apply_layout
                tree, _ = transfer_layout(self, self, (dock,), dock, anchor, placement, before)
                qt.QDockWidget.setFloating(dock, False)
                apply_layout(self, tree)
            dock.raise_()
            self._sync_layout_order()
        except Exception:
            snapshot.restore(self)
            if focus is not None and isValid(focus):
                focus.setFocus()
            return False
        finally:
            self._transferring = False
        self._activate(dock)
        self._update_drop_target()
        if tuple(self.docks) != snapshot.docks:
            self.tabs_changed.emit()
        return True

    def allows_placement(self, docks, placement, anchor=None):
        if placement not in ('tabs', 'left', 'right'):
            return False
        if self.policy is None:
            return True
        if placement not in self.policy.placements:
            return False
        if self.policy.split_pane_width and placement != 'tabs':
            from .workspace_layout import split_fits
            if not split_fits(self, docks, anchor):
                return False
        if self.policy.max_groups is None:
            return True
        source = docks[0].workspace
        def group_count(items):
            return len({frozenset([dock, *dock.workspace.tabifiedDockWidgets(dock)]) for dock in items})
        remaining = group_count([dock for dock in self.docks if dock not in docks])
        incoming = group_count(docks)
        return remaining + incoming - int(remaining > 0 and placement == 'tabs') <= self.policy.max_groups

    def _can_adopt_group(self, docks, *, force=False, placement='tabs', anchor=None):
        if not docks or any(not isValid(dock) for dock in docks):
            return False
        source = docks[0].workspace
        if (not isValid(self) or not isValid(source) or source is self
                or self._closing or source._closing or self._close_target is not None or source._close_target is not None
                or self._in_close or source._in_close or self._transferring or source._transferring
                or self.dock_group != source.dock_group or len(set(docks)) != len(docks)
                or not self.allows_placement(docks, placement, anchor)
                or (anchor is not None and (anchor not in self.docks or anchor.isFloating()))
                or any(dock.workspace is not source or dock not in source.docks for dock in docks)):
            return False
        if (self.policy and self.policy.max_tabs is not None
                and len(self.docks) + len(docks) > self.policy.max_tabs):
            return False
        if source.policy:
            minimum = source.policy.minimum_detached_tabs if source.is_detached else source.policy.minimum_main_tabs
            if len(source.docks) - len(docks) < minimum:
                return False
        if not force and (any(not source.can_move_tab(dock, destination=self) for dock in docks)
                          or (len(docks) == len(source.docks) and not source.is_detached
                              and source.policy and not source.policy.allow_last_tab_detach)):
            return False
        return True

    def adopt_group(self, docks, *, force=False, placement='tabs', anchor=None, before=None):
        """Move docks from one owner as a unit, preserving their split groups.

        For tab placement, before=True/False inserts beside the anchor. The
        default appends to its tab group. Other incoming groups keep their splits.
        """
        docks = tuple(docks)
        if not self._can_adopt_group(docks, force=force, placement=placement, anchor=anchor):
            return False
        source = docks[0].workspace
        from .workspace_layout import transfer_layout, project_layout, remember_join
        origin = _WorkspaceSnapshot.capture(source)
        destination = _WorkspaceSnapshot.capture(self)
        floating = {dock: dock.geometry() for dock in docks if dock.isFloating()}
        active = origin.active if origin.active in docks else None
        focus = source.window().focusWidget()
        original_focus = qt.QApplication.focusWidget()
        anchor = anchor or self._docked_anchor()
        group_layout = len(docks) > 1 or before is not None
        touched = []
        source._transferring = self._transferring = True
        try:
            if group_layout:
                tree, active = transfer_layout(source, self, docks, active, anchor, placement, before)
            else:
                active = docks[0]
            moving_focus = focus is not None and active.isAncestorOf(focus)
            self._hide_drop_target()
            for dock in docks:
                touched.append(dock)
                self._take_dock(source, dock)
            if group_layout:
                project_layout(self, tree, active)
            else:
                self.arrange(active, placement, anchor=anchor)
                remember_join(self, docks, anchor, selected=active)
            if any(dock.parentWidget() is not self or dock not in self.docks
                   or self.dockWidgetArea(dock) == qt.Qt.DockWidgetArea.NoDockWidgetArea for dock in docks):
                raise RuntimeError('Destination did not retain the transferred docks')
            if origin.active in docks:
                index = origin.docks.index(origin.active)
                source.active_dock = source.docks[min(index, len(source.docks)-1)] if source.docks else None
                if source.active_dock:
                    source.active_dock.raise_()
            active.show()
            active.raise_()
            self.active_dock = active
            self._sync_layout_order()
        except Exception:
            for dock in touched:
                with qt.QSignalBlocker(dock):
                    self.removeDockWidget(dock)
                    dock.removeEventFilter(self)
                    dock.setParent(source)
                    dock.workspace = source
                    dock.installEventFilter(source)
                    source.addDockWidget(qt.Qt.DockWidgetArea.LeftDockWidgetArea, dock)
            destination.restore(self)
            origin.restore(source)
            for dock, rect in floating.items():
                qt.QDockWidget.setFloating(dock, True)
                dock.setGeometry(rect)
            if original_focus is not None and isValid(original_focus):
                original_focus.setFocus()
            return False
        finally:
            source._update_drop_target()
            self._update_drop_target()
            source._transferring = self._transferring = False
        if moving_focus and isValid(focus):
            self.window().activateWindow()
            focus.setFocus()
        for dock in docks:
            dock.owner_changed.emit(self)
        if origin.active is not source.active_dock:
            source.active_changed.emit(source.active_view)
        self.active_changed.emit(self.active_view)
        source.tabs_changed.emit()
        self.tabs_changed.emit()
        source._cleanup_empty_container()
        return True

    def _take_dock(self, source, dock):
        with qt.QSignalBlocker(dock):
            source.removeDockWidget(dock)
            source.docks.remove(dock)
            dock.removeEventFilter(source)
            dock.setParent(self)
            dock.workspace = self
            dock.installEventFilter(self)
            self.docks.append(dock)
            self.addDockWidget(qt.Qt.DockWidgetArea.LeftDockWidgetArea, dock)
            qt.QDockWidget.setFloating(dock, False)

    def return_to_main(self, dock):
        main = self.main_workspace
        restore = main.reveal_for_drop(main.window().frameGeometry().center())
        accepted = main.adopt(dock)
        if not accepted and callable(restore):
            restore()
        return accepted

    def reveal_for_drop(self, point):
        """Reveal a destination; return an undo callback for an abandoned preview."""
        main = self.main_workspace
        if main.drop_reveal is not None and main.window().frameGeometry().contains(point):
            return main.drop_reveal()
        if self.is_detached:
            return main.reveal_for_drop(point)

    def can_close_tab(self, dock):
        if dock not in self.docks:
            return False
        if self._closing or (self.policy is None and dock.isFloating()):
            return True
        minimum = int(self.keep_one_tab)
        if self.policy is not None:
            minimum = max(minimum, self.policy.minimum_detached_tabs if self.is_detached else self.policy.minimum_main_tabs)
        return sum(not item.isFloating() for item in self.docks) > minimum

    def close_active(self):
        if self.active_dock:
            self.active_dock.close()

    def request_tab_close(self, dock, *, retry=False):
        if not self.can_close_tab(dock):
            return CloseOutcome.VETOED
        if self._in_close or self._close_target is not None or (dock.close_pending and not retry):
            return CloseOutcome.PENDING
        self._in_close = True
        try:
            outcome = dock.preflight_close()
            if outcome is CloseOutcome.ACCEPTED:
                finish = getattr(dock.widget(), 'finish_close_decision', None)
                if finish and not finish():
                    dock.cancel_close()
                    return CloseOutcome.VETOED
                return dock.commit_close()
            return outcome
        finally:
            self._finish_close_dispatch()

    def _finish_close_dispatch(self):
        self._in_close = False
        for dock in self._deferred_idle:
            if isValid(dock):
                qt.QTimer.singleShot(0, dock, lambda item=dock: self._retry_view_close(item))
        self._deferred_idle.clear()

    def _retry_view_close(self, dock):
        if not isValid(dock) or not dock.close_pending:
            return
        if self._in_close:
            self._deferred_idle.add(dock)
            return
        if dock in self._retiring:
            dock.commit_close()
            if dock in self._retiring:
                return
        target = self._close_target
        if target is not None and isValid(target):
            self._idle_dock = dock
            try:
                target.close()
            finally:
                self._idle_dock = None
        elif dock in self.docks:
            self.request_tab_close(dock, retry=True)

    def dispose_dock(self, dock):
        """Release a visible or retired dock only after its owner accepts disposal."""
        if dock in self._retiring:
            self._retiring.remove(dock)
            self._cleanup_empty_container()
        elif dock in self.docks:
            dock.hide()
            self.remove_view(dock)
        else:
            return
        dock.deleteLater()

    def remove_view(self, dock):
        self.docks.remove(dock)
        self.removeDockWidget(dock)
        if self.active_dock is dock:
            self.active_dock = self.docks[-1] if self.docks else None
            if self.active_dock:
                self.active_dock.raise_()
            self.active_changed.emit(self.active_view)
        self._update_drop_target()
        self.tabs_changed.emit()
        self._cleanup_empty_container()

    def retire_view(self, dock):
        """Remove the visible tab immediately, retaining its worker owners until idle."""
        if dock not in self.docks:
            return
        self._retiring.append(dock)
        dock.hide()
        self.remove_view(dock)

    def finish_close_decisions(self, *, include_detached=True):
        """Finish approved storage work while all participating docks still exist."""
        docks = self.all_docks if include_detached and not self.is_detached else self.docks
        if any(not dock.approval_is_current() for dock in docks if isValid(dock)):
            self.cancel_close(include_detached=include_detached)
            self.close_veto = True
            return False
        for dock in tuple(docks):
            if isValid(dock) and dock._close_phase is _ClosePhase.APPROVED:
                finish = getattr(dock.widget(), 'finish_close_decision', None)
                if finish and not finish():
                    self.cancel_close(include_detached=include_detached)
                    self.close_veto = True
                    return False
        return True

    def native_close_decisions(self, *, include_detached=True):
        docks = self.all_docks if include_detached and not self.is_detached else self.docks
        return [dock for dock in docks if dock._close_phase is not _ClosePhase.COMPLETE
                and getattr(dock.widget(), 'needs_native_close_decision', False)]

    def explain_native_close(self):
        window = self.window()
        if isinstance(window, qt.QMainWindow):
            window.statusBar().showMessage(
                'Close a tab with a custom close dialog individually, then retry closing the window.')

    def preflight_close(self, *, include_detached=True, retry_window=None):
        docks = self.all_docks if include_detached and not self.is_detached else list(self.docks)
        self.close_veto = False
        if len(self.native_close_decisions(include_detached=include_detached)) > 1:
            self.explain_native_close()
            self.close_veto = True
            self.cancel_close(include_detached=include_detached)
            return CloseOutcome.VETOED
        for dock in docks:
            if not isValid(dock) or dock not in dock.workspace.docks:
                continue
            if retry_window is not None:
                dock.workspace._close_target = retry_window
            outcome = dock.preflight_close()
            if outcome is not CloseOutcome.ACCEPTED:
                self.close_veto = outcome is CloseOutcome.VETOED
                if self.close_veto:
                    self.cancel_close(include_detached=include_detached)
                return outcome
        return CloseOutcome.ACCEPTED

    def cancel_close(self, *, include_detached=True):
        self._closing = False
        self._close_target = None
        for dock in self.docks:
            dock.cancel_close()
        if include_detached and not self.is_detached:
            for window in self.detached_windows:
                if isValid(window):
                    window.workspace.cancel_close(include_detached=False)
        self._update_drop_target()

    def request_window_close(self, *, shutdown=False):
        if self._in_close:
            return CloseOutcome.PENDING
        if not shutdown and self._close_target is not None:
            if self._close_target is not self.window() or (self._idle_dock is None and any(d.close_pending for d in self.docks)):
                return CloseOutcome.PENDING
        self._in_close = True
        try:
            self._close_target = self.window()
            decision = self.preflight_close(include_detached=shutdown, retry_window=self.window())
            if decision is not CloseOutcome.ACCEPTED:
                return decision
            owners = [self]
            if shutdown and not self.is_detached:
                owners.extend(window.workspace for window in self.detached_windows if isValid(window))
            # One-phase external widgets decide at the beginning of commit.
            # Every other view still owns its original dock if that widget vetoes.
            for dock in self.native_close_decisions(include_detached=shutdown):
                result = dock.commit_close(remove=not shutdown)
                if result is not CloseOutcome.ACCEPTED:
                    if result is CloseOutcome.VETOED:
                        self.cancel_close(include_detached=shutdown)
                        self.close_veto = True
                    return result
            if not self.finish_close_decisions(include_detached=shutdown):
                return CloseOutcome.VETOED
            pending = False
            for owner in owners:
                owner._closing = True
                owner._update_drop_target()
                for dock in tuple(owner.docks):
                    if dock not in owner.docks:
                        continue
                    result = dock.commit_close(remove=not shutdown)
                    if result is CloseOutcome.VETOED:
                        self.cancel_close(include_detached=shutdown)
                        self.close_veto = True
                        return result
                    pending |= result is CloseOutcome.PENDING
                pending |= bool(owner._retiring or (not shutdown and owner.docks))
            if not pending:
                for owner in owners:
                    owner._close_target = None
            return CloseOutcome.PENDING if pending else CloseOutcome.ACCEPTED
        finally:
            self._finish_close_dispatch()

    def prepare_close(self):
        """Compatibility entry point for application-wide cooperative shutdown."""
        return self.request_window_close(shutdown=True) is CloseOutcome.ACCEPTED

    def closeEvent(self, event):
        if self.prepare_close():
            event.accept()
        else:
            event.ignore()
