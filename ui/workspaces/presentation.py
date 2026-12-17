"""Qt tab/header reconciliation separate from dock transfer and retirement."""

# ----------------------------------------------------------------------------------------------------------------------
# AUTHORSHIP INFORMATION - THIS FILE BELONGS TO MARC-ANDRE VOYER HELPER FUNCTIONS CODEBASE

__author__ = 'Marc-André Voyer'
__copyright__ = 'Copyright (C) 2020-2026, Marc-André Voyer'
__license__ = "MIT License"
__maintainer__ = 'Marc-André Voyer'
__email__ = 'marcandre.voyer@gmail.com'
__status__ = 'Production'

# ----------------------------------------------------------------------------------------------------------------------

from .. import pyside as qt
from shiboken6 import isValid
from .workspace_policy import header_visible
from .native_tabs import dock_map, dock_tabs, native_bars
from .headers import _WorkspaceTabStyle, _tab_button, set_tab_close_button, set_tab_dirty
from .tab_metrics import CONTROL_GAP, PRIMARY_CONTROL_SLOT, PRIMARY_OVERFLOW_MAXIMUM, PRIMARY_TABS, fair_width


class WorkspaceHeaderPresentation:
    def __init__(self, workspace):
        self.workspace = workspace
        self.pending = False

    def refresh(self):
        workspace = self.workspace
        if not isValid(workspace):
            return
        self.pending = False
        if workspace._closing:
            return
        if workspace.policy and workspace.policy.split_pane_width:
            from .workspace_layout import refresh_compact_layout
            refresh_compact_layout(workspace)
        empty = workspace.empty_new_button.parentWidget()
        height = self._height(empty)
        if empty.height() != height:
            empty.setFixedHeight(height)
        self._refresh_dock_headers(workspace)
        self._refresh_tab_bars(workspace)

    def _height(self, widget):
        policy = self.workspace.policy
        return max(PRIMARY_TABS.height_for(widget), policy.header_height if policy else 0)

    def _refresh_dock_headers(self, workspace):
        for dock in workspace.docks:
            grouped = not dock.isFloating() and bool(workspace.tabifiedDockWidgets(dock))
            visible = workspace.policy is None or header_visible(workspace.policy, len(workspace.docks), workspace.is_detached)
            visible = visible or (workspace.allow_new_tabs and getattr(dock.widget(), 'workspace_controls', None) is None)
            height = self._height(dock.tab_header) if visible and not grouped else 0
            self.view_controls(dock, not visible)
            if dock.tab_header.minimumHeight() != height or dock.tab_header.maximumHeight() != height:
                dock.tab_header.setFixedHeight(height)
            # Qt collapses dock title widgets instead of hiding them. Explicitly
            # hide their controls too; otherwise native layout transitions can
            # leave a child + painted at the header's default position.
            dock.tab_header.new_button.setVisible(height > 0 and workspace.allow_new_tabs)
            dock.tab_header.title.setVisible(height > 0)
            dock.tab_header.return_button.setVisible(
                height > 0 and workspace.is_detached and workspace.can_move_tab(dock)
                and getattr(dock.widget(), 'workspace_controls', None) is None)
            set_tab_dirty(dock.tab_header.close_button, bool(dock.widget().property('workspace_tab_dirty')))
            dock.tab_header.update()
            dock.tab_header.close_button.setVisible(height > 0 and workspace.can_close_tab(dock))
            dock.tab_header.close_button.setEnabled(workspace.can_close_tab(dock))

    def _refresh_tab_bars(self, workspace):
        identities = dock_map(workspace.docks)
        order_changed = False
        selected = None
        for bar in native_bars(workspace):
            tabs = dock_tabs(bar, identities)
            if not tabs or tabs[0] is None:
                if hasattr(bar, 'workspace_plus'):
                    bar.workspace_plus.hide()
                continue
            visible = workspace.policy is None or header_visible(workspace.policy, bar.count(), workspace.is_detached)
            header_height = self._height(bar)
            height = header_height if visible else 0
            if bar.minimumHeight() != height or bar.maximumHeight() != height:
                bar.setFixedHeight(height)
            if bar.isVisibleTo(workspace) != visible:
                bar.setVisible(visible)
            # Each setter relayouts the bar even when unchanged; this runs on
            # every resize, so only touch settings that differ.
            if bar.expanding():
                bar.setExpanding(False)
            if not bar.isMovable():
                bar.setMovable(True)
            if bar.elideMode() != qt.Qt.TextElideMode.ElideRight:
                bar.setElideMode(qt.Qt.TextElideMode.ElideRight)
            if not bar.usesScrollButtons():
                bar.setUsesScrollButtons(True)
            if not hasattr(bar, 'workspace_plus'):
                bar.installEventFilter(workspace)
                bar.setDrawBase(False)
                bar.workspace_style = _WorkspaceTabStyle()
                bar.workspace_style.setParent(bar)
                bar.setStyle(bar.workspace_style)
                bar.setFocusPolicy(qt.Qt.FocusPolicy.StrongFocus)
                bar.setIconSize(qt.QSize(PRIMARY_TABS.icon, PRIMARY_TABS.icon))
                bar.workspace_plus = _tab_button('new', 'New tab', bar, lambda: workspace.request_new_view())
                bar.currentChanged.connect(workspace._schedule_tab_headers)
                bar.tabMoved.connect(lambda source, target, owner=bar: workspace._tab_order_changed(owner))
                bar.currentChanged.connect(lambda index, owner=bar: workspace._activate(workspace._tab_dock(owner, index)))
            slot = PRIMARY_CONTROL_SLOT
            plus_width = slot if workspace.allow_new_tabs else 0
            tab_budget = max(0, bar.width() - plus_width - CONTROL_GAP)
            target_width = tab_budget // bar.count()
            minimum = PRIMARY_TABS.minimum_width
            if target_width < minimum:
                # Make Qt scroll as soon as the tabs would invade the plus slot.
                minimum = max(minimum, bar.width() // bar.count() + 1)
                maximum = PRIMARY_OVERFLOW_MAXIMUM
            else:
                # Full titles while they fit; the longest titles share the rest.
                maximum = max(target_width, fair_width(self._title_widths(bar), tab_budget))
            style = PRIMARY_TABS.tab_style(header_height, minimum, maximum,
                                          scroller=2 * slot + plus_width + CONTROL_GAP)
            if bar.styleSheet() != style:
                bar.setStyleSheet(style)
            bar.workspace_tab_limit = maximum
            for index, dock in enumerate(tabs):
                if dock is None or not isValid(dock) or dock.workspace is not workspace:
                    continue
                if dock.property('workspace_show_icon'):
                    icon = dock.windowIcon()
                    if bar.tabIcon(index).cacheKey() != icon.cacheKey():
                        bar.setTabIcon(index, icon)
                button = bar.tabButton(index, qt.QTabBar.ButtonPosition.RightSide)
                if button is None:
                    button = _tab_button('close', 'Close tab', bar)
                    button.clicked.connect(lambda checked=False, owner=button: owner.dock.close())
                    set_tab_close_button(bar, index, button)
                button.dock = dock
                set_tab_dirty(button, bool(dock.widget().property('workspace_tab_dirty')))
                can_close = workspace.can_close_tab(dock)
                button.setVisible(can_close)
                button.setEnabled(can_close)
            arrows = [bar.findChild(qt.QToolButton, name)
                      for name in ('ScrollLeftButton', 'ScrollRightButton')]
            overflow = all(arrow is not None and arrow.isVisible() for arrow in arrows)
            y = (bar.height() - PRIMARY_TABS.button) // 2
            for index, arrow in enumerate(arrows):
                if arrow is not None:
                    if not hasattr(arrow, 'workspace_connected'):
                        arrow.clicked.connect(workspace._schedule_tab_headers)
                        arrow.workspace_connected = True
                        arrow.setFocusPolicy(qt.Qt.FocusPolicy.StrongFocus)
                        arrow.setAccessibleName(('Scroll tabs left', 'Scroll tabs right')[index])
                    if overflow:
                        self._place_control(bar, arrow, (2 - index) * slot + plus_width, y)
                        arrow.raise_()
            self._place_control(bar, bar.workspace_plus, slot, y)
            bar.workspace_plus.setVisible(visible and workspace.allow_new_tabs)
            bar.workspace_plus.raise_()
            current = bar.currentIndex()
            if workspace.active_dock in tabs and 0 <= current < len(tabs):
                selected = tabs[current]
            if not workspace.transferring and workspace._compact_layout is None:
                order_changed |= workspace._sync_tab_order(bar, tabs)
        if selected is not None and isValid(selected):
            workspace._activate(selected)
        if order_changed:
            workspace._schedule_tab_headers()
            workspace.tabs_changed.emit()

    @staticmethod
    def _title_widths(bar):
        """Each tab's width with its whole title. The native bars cannot report it
        past the current limit, so a cut tab adds its title's width to the frame
        (padding, icon, close button) measured on a tab that is not cut."""
        limit = getattr(bar, 'workspace_tab_limit', None)
        measure = bar.fontMetrics().horizontalAdvance
        hints = [bar.tabSizeHint(index).width() for index in range(bar.count())]
        def icon(index):
            return PRIMARY_TABS.icon + 4 if not bar.tabIcon(index).isNull() else 0
        frames = [hint - measure(bar.tabText(index)) - icon(index) for index, hint in enumerate(hints)
                  if limit is None or hint < limit]
        frame = max(frames, default=2 * PRIMARY_TABS.padding + PRIMARY_TABS.button + 32)
        return [hint if limit is None or hint < limit
                else measure(bar.tabText(index)) + icon(index) + frame
                for index, hint in enumerate(hints)]

    @staticmethod
    def _place_control(bar, button, inset, y):
        logical = qt.QRect(bar.width() - inset, y, PRIMARY_TABS.button, PRIMARY_TABS.button)
        rect = qt.QStyle.visualRect(bar.layoutDirection(), bar.rect(), logical)
        if button.geometry() != rect:
            button.setGeometry(rect)

    def view_controls(self, dock, single):
        workspace = self.workspace
        layout = getattr(dock.widget(), 'workspace_controls', None)
        if layout is None:
            return
        if not hasattr(dock, 'workspace_buttons'):
            dock.workspace_buttons = qt.QWidget(dock.widget())
            row = qt.QHBoxLayout(dock.workspace_buttons)
            row.setContentsMargins(0, 0, 0, 0)
            dock.return_button = _tab_button('return', 'Dock to Main Window', dock.workspace_buttons,
                                            lambda: dock.workspace.return_to_main(dock))
            dock.local_new_button = _tab_button('new', 'New tab', dock.workspace_buttons,
                                                lambda: dock.workspace.request_new_view())
            row.addWidget(dock.return_button)
            row.addWidget(dock.local_new_button)
            layout.addWidget(dock.workspace_buttons)
        dock.return_button.setVisible(workspace.is_detached and workspace.can_move_tab(dock))
        dock.local_new_button.setVisible(workspace.allow_new_tabs)
        dock.workspace_buttons.setVisible(single and (workspace.allow_new_tabs or workspace.is_detached))
        controls_widget = getattr(dock.widget(), 'workspace_controls_widget', None)
        if controls_widget is not None:
            controls_widget.setVisible(single and (workspace.allow_new_tabs or workspace.is_detached))

