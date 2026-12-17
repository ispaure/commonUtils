"""Tab gestures confined to an explicit widget boundary; never create windows."""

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
from .headers import _WorkspaceTabStyle, _tab_button, set_tab_close_button, set_tab_dirty
from .tab_metrics import SECONDARY_TABS, fair_width

# Tabs size themselves (``tabSizeHint``); the style sheet's own limit stays out of the way.
_UNCAPPED = 4096
from .tab_insertion import TabInsertionPreview, insertion_slot
from .workspace_drag import horizontal_drop_location
from .tab_commands import install_tab_cycling


class ScopedTabBar(qt.QTabBar):
    """Host owns moves/buffers. groups() returns current QTabWidgets in boundary.

    move_tab(view, target, placement, index) accepts/rejects the final operation.
    A drop on a header inserts/reorders; content uses shared side snap geometry.
    """
    def __init__(self, group, boundary, groups, move_tab, can_move=None, *, external_drop=None, focus_page=None):
        super().__init__(group)
        self.group, self.boundary = group, boundary
        self.groups, self.move_tab = groups, move_tab
        self.can_move = can_move
        self.external_drop = external_drop
        self.focus_page = focus_page
        install_tab_cycling(group, self.cycle)
        self.press = self.view = None
        self.dragging = False
        self._observing_gesture = False
        self._preview_bar = None
        self.insertion = TabInsertionPreview(self)
        self.preview = self._new_preview()
        self.setFocusPolicy(qt.Qt.FocusPolicy.StrongFocus)
        self.setElideMode(qt.Qt.TextElideMode.ElideRight)
        self.setDrawBase(False)
        self.workspace_style = _WorkspaceTabStyle()
        self.workspace_style.setParent(self)
        self.setStyle(self.workspace_style)
        self.setUsesScrollButtons(True)
        self.setExpanding(False)
        self.setIconSize(qt.QSize(SECONDARY_TABS.icon, SECONDARY_TABS.icon))
        self._refresh_density()
        group.setProperty('workspace_scoped_tabs', True)
        group.setStyleSheet(group.styleSheet() +
                            '\nQTabWidget[workspace_scoped_tabs="true"]::tab-bar { alignment: left; }')
        self.setAcceptDrops(external_drop is not None)
        if external_drop is not None:
            group.setAcceptDrops(True)
        # A resized group can show more (or less) of each title.
        self._width_cap = None
        group.installEventFilter(self)

    def _new_preview(self):
        band = qt.QRubberBand(qt.QRubberBand.Shape.Rectangle, self.group)
        self.destroyed.connect(band.deleteLater)
        return band

    def tabInserted(self, index):
        super().tabInserted(index)
        if not self.tabsClosable():
            return
        button = _tab_button('close', 'Close tab', self, metrics=SECONDARY_TABS)
        def close():
            current = self.tabAt(button.pos() + button.rect().center())
            if current >= 0:
                self.tabCloseRequested.emit(current)
        button.clicked.connect(close)
        set_tab_close_button(self, index, button)
        self.refresh_tab_details(index)

    def refresh_tab_details(self, index):
        """Reapply current view identity and dirty state after a rename or edit."""
        view = self.group.widget(index)
        if view is None:
            return
        self.setTabToolTip(index, view.property('workspace_tab_tooltip') or self.tabText(index))
        button = self.tabButton(index, qt.QTabBar.ButtonPosition.RightSide)
        if button is not None:
            set_tab_dirty(button, bool(view.property('workspace_tab_dirty')))

    def _refresh_density(self):
        metrics = SECONDARY_TABS
        height = metrics.height_for(self)
        self.setFixedHeight(height)
        self.setStyleSheet(metrics.tab_style(height, metrics.minimum_width, _UNCAPPED,
                                             scroller=2 * metrics.button))

    def tabSizeHint(self, index):
        """Full titles while the row has room; past that, the longest titles share
        what is left, never narrower than ``maximum_width`` (the row then scrolls)."""
        size = super().tabSizeHint(index)
        cap = self._fair_cap()
        if size.width() > cap:
            size.setWidth(cap)
        return size

    def _fair_cap(self):
        metrics = SECONDARY_TABS
        naturals = [super(ScopedTabBar, self).tabSizeHint(index).width() for index in range(self.count())]
        # Leave room for the scroll arrows Qt shows when the row overflows.
        budget = self.group.width() - 2 * metrics.button
        return max(metrics.maximum_width, fair_width(naturals, budget))

    def _refit(self):
        cap = self._fair_cap()
        if cap != self._width_cap:
            self._width_cap = cap
            # Qt lays the tabs out again (and re-elides their titles).
            self.setElideMode(self.elideMode())

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() == qt.QEvent.Type.FontChange:
            self._refresh_density()

    def target(self, global_point):
        if self.view is not None and (not isValid(self.view) or self.group.indexOf(self.view) < 0):
            return None
        point = self.boundary.mapFromGlobal(global_point)
        if not self.boundary.rect().contains(point):
            return None
        for group in self.groups():
            if not isValid(group) or not group.isVisible() or not self.boundary.isAncestorOf(group):
                continue
            local = group.mapFromGlobal(global_point)
            if not group.rect().contains(local):
                continue
            bar = group.tabBar()
            on_bar = bar.mapFromGlobal(global_point)
            rect = qt.QRect(group.mapTo(self.boundary, qt.QPoint()), group.size())
            if not group.count() or 0 <= on_bar.y() < bar.height():
                slot = insertion_slot(bar, on_bar)
                moving = group.indexOf(self.view) if group is self.group and self.view is not None else -1
                result = (group, 'tabs', slot - (0 <= moving < slot), rect)
            else:
                placement, preview = horizontal_drop_location(rect, point)
                result = (group, placement, group.count(), preview)
            if self.view is not None and self.can_move is not None and not self.can_move(self.view, *result[:3]):
                return None
            return result
        return None

    def cycle(self, focused, step, *, preview=False):
        count = self.group.count()
        if count < 2 or self.dragging:
            return False
        if not preview:
            self.group.setCurrentIndex((self.group.currentIndex() + step) % count)
            if focused is not self and self.focus_page is not None:
                self.focus_page(self.group.currentWidget(), qt.Qt.FocusReason.OtherFocusReason)
            else:
                self.setFocus(qt.Qt.FocusReason.TabFocusReason)
        return True

    def mousePressEvent(self, event):
        if event.button() == qt.Qt.MouseButton.LeftButton:
            self.cancel_drag()
            self.setFocus(qt.Qt.FocusReason.MouseFocusReason)
            index = self.tabAt(event.position().toPoint())
            self.press = event.globalPosition().toPoint()
            self.view = self.group.widget(index) if index >= 0 else None
            if self.view is not None:
                qt.QApplication.instance().installEventFilter(self)
                self._observing_gesture = True
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self.view is not None and not event.buttons() & qt.Qt.MouseButton.LeftButton:
            self.cancel_drag()
        if self.view is not None and event.buttons() & qt.Qt.MouseButton.LeftButton:
            point = event.globalPosition().toPoint()
            if self.dragging or (point - self.press).manhattanLength() >= qt.QApplication.startDragDistance():
                self.dragging = True
                target = self.target(point)
                if target:
                    self.show_target(target, point)
                else:
                    self.clear_target()
                return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if event.button() != qt.Qt.MouseButton.LeftButton:
            super().mouseReleaseEvent(event)
            return
        dragging = self.dragging
        target = self.target(event.globalPosition().toPoint()) if dragging else None
        view = self.view
        clicked = not dragging and self.group.widget(self.tabAt(event.position().toPoint())) is view
        self.cancel_drag()
        super().mouseReleaseEvent(event)
        if target and view is not None and isValid(view) and self.group.indexOf(view) >= 0:
            self.move_tab(view, *target[:3])
        elif clicked and view is not None and isValid(view) and self.group.currentWidget() is view:
            if self.focus_page is not None:
                self.focus_page(view, qt.Qt.FocusReason.MouseFocusReason)

    def show_target(self, target, point):
        if not isValid(self.preview):
            self.preview = self._new_preview()
        group, placement, _, rect = target
        bar = group.tabBar()
        over_tabs = placement == 'tabs' and 0 <= bar.mapFromGlobal(point).y() < bar.height()
        if self._preview_bar is not None and (not over_tabs or self._preview_bar is not bar):
            if isValid(self._preview_bar):
                self._preview_bar.insertion.clear()
            self._preview_bar = None
        if over_tabs:
            self.preview.hide()
            self._preview_bar = bar
            source = self.group.indexOf(self.view)
            bar.insertion.show_slot(insertion_slot(bar, bar.mapFromGlobal(point)),
                                    source if group is self.group else -1, self.tabRect(source).width())
        else:
            if self.preview.parentWidget() is not group:
                self.preview.setParent(group)
            local = group.mapFrom(self.boundary, rect.topLeft())
            self.preview.setGeometry(qt.QRect(local, rect.size()))
            self.preview.show()
            self.preview.raise_()

    def clear_target(self):
        if isValid(self.preview):
            self.preview.hide()
        if self._preview_bar is not None:
            if isValid(self._preview_bar):
                self._preview_bar.insertion.clear()
            self._preview_bar = None

    def _file_drop(self, event, point=None, *, commit=False):
        point = event.position().toPoint() if point is None else point
        slot = insertion_slot(self, point)
        if (self.external_drop is not None and event.possibleActions() & qt.Qt.DropAction.CopyAction
                and self.external_drop(event, self.group, slot, commit)):
            if not commit:
                self.insertion.show_slot(slot)
            event.setDropAction(qt.Qt.DropAction.CopyAction)
            event.accept()
        else:
            self.insertion.clear()
            event.ignore()

    def dragEnterEvent(self, event):
        self._file_drop(event)

    def dragMoveEvent(self, event):
        self._file_drop(event)

    def dragLeaveEvent(self, event):
        self.insertion.clear()
        event.accept()

    def dropEvent(self, event):
        self.insertion.clear()
        self._file_drop(event, commit=True)

    def cancel_drag(self):
        if self._observing_gesture:
            qt.QApplication.instance().removeEventFilter(self)
            self._observing_gesture = False
        self.clear_target()
        if isValid(self.preview) and self.preview.parentWidget() is not self.group:
            self.preview.setParent(self.group)
        self.press = self.view = None
        self.dragging = False

    def eventFilter(self, watched, event):
        if watched is self.group and event.type() == qt.QEvent.Type.Resize:
            self._refit()
        if watched is self.group and self.external_drop is not None:
            kind = event.type()
            if kind == qt.QEvent.Type.DragLeave:
                self.insertion.clear()
            elif kind in (qt.QEvent.Type.DragEnter, qt.QEvent.Type.DragMove, qt.QEvent.Type.Drop):
                point = self.mapFrom(self.group, event.position().toPoint())
                if 0 <= point.y() < self.height():
                    self._file_drop(event, point, commit=kind == qt.QEvent.Type.Drop)
                    return event.isAccepted()
                self.insertion.clear()
        # Native capture can transfer when the pointer crosses child widgets.
        # Observe only this press/release sequence, so the destination cannot
        # consume its release and leave the source's snap preview stranded.
        if self.view is not None:
            kind = event.type()
            if kind == qt.QEvent.Type.Hide and watched in (self, self.group, self.boundary):
                self.cancel_drag()
            elif (kind == qt.QEvent.Type.ApplicationDeactivate or
                    kind in (qt.QEvent.Type.WindowDeactivate, qt.QEvent.Type.Close) and watched is self.window()):
                self.cancel_drag()
            elif kind == qt.QEvent.Type.KeyPress and event.key() == qt.Qt.Key.Key_Escape:
                self.cancel_drag()
                event.accept()
                return True
            elif watched is not self:
                if kind == qt.QEvent.Type.MouseMove:
                    if not event.buttons() & qt.Qt.MouseButton.LeftButton:
                        self.cancel_drag()
                    else:
                        self.mouseMoveEvent(self._source_mouse_event(event))
                        return self.dragging
                elif kind == qt.QEvent.Type.MouseButtonRelease and event.button() == qt.Qt.MouseButton.LeftButton:
                    dragging = self.dragging
                    self.mouseReleaseEvent(self._source_mouse_event(event))
                    return dragging
                elif kind == qt.QEvent.Type.MouseButtonPress:
                    self.cancel_drag()
        return super().eventFilter(watched, event)

    def _source_mouse_event(self, event):
        return qt.QMouseEvent(event.type(),
            qt.QPointF(self.mapFromGlobal(event.globalPosition().toPoint())),
            event.globalPosition(), event.button(), event.buttons(), event.modifiers())

    def keyPressEvent(self, event):
        if event.key() == qt.Qt.Key.Key_Escape:
            self.cancel_drag()
            event.accept()
        else:
            super().keyPressEvent(event)
