"""Explicit tab drop targets supplement Qt's platform-dependent dock dragging."""

# ----------------------------------------------------------------------------------------------------------------------
# AUTHORSHIP INFORMATION - THIS FILE BELONGS TO MARC-ANDRE VOYER HELPER FUNCTIONS CODEBASE

__author__ = 'Marc-André Voyer'
__copyright__ = 'Copyright (C) 2020-2026, Marc-André Voyer'
__license__ = "MIT License"
__maintainer__ = 'Marc-André Voyer'
__email__ = 'marcandre.voyer@gmail.com'
__status__ = 'Production'

# ----------------------------------------------------------------------------------------------------------------------

from weakref import WeakValueDictionary
from uuid import uuid4
from .. import pyside as qt
from shiboken6 import isValid
from .drops import DropCoordinator

MIME = 'application/x-commonutils-workspace-tab'
_docks = WeakValueDictionary()


def horizontal_drop_location(rect, point):
    """Shared left/center/right snapping geometry, in the caller's coordinates."""
    fraction = (point.x() - rect.left()) / max(1, rect.width())
    placement = 'left' if fraction < .25 else 'right' if fraction > .75 else 'tabs'
    preview = qt.QRect(rect)
    if placement != 'tabs':
        preview.setWidth(rect.width() // 2)
        if placement == 'right':
            preview.moveRight(rect.right())
    return placement, preview


def workspace_window_at(point, *, excluding=None):
    from .workspace import _workspaces
    return any(isValid(owner) and owner.window() is not excluding and owner.window().isVisible()
               and not owner.window().isMinimized() and owner.window().frameGeometry().contains(point)
               for owner in tuple(_workspaces))


class DockWindowDrag(qt.QObject):
    """Move the actual pane and resolve drops consistently on every platform."""
    def __init__(self, workspace, dock, point, origin):
        super().__init__(workspace)
        self.workspace, self.dock = workspace, dock
        self.original_state = workspace.saveState()
        self.original_geometry = dock.geometry()
        self.original_floating = dock.isFloating()
        self.original_active = workspace.active_dock
        self.original_focus = workspace.window().focusWidget()
        self._finished = False
        self.drop = DropCoordinator(self.workspace)
        self.hotspot = dock.mapFromGlobal(origin)
        self.hotspot.setY(max(15, self.hotspot.y()))
        size = dock.size()
        qt.QDockWidget.setFloating(dock, True)
        dock.resize(size)
        dock.show(); dock.raise_()
        dock.tab_header.grabMouse()
        qt.QApplication.instance().installEventFilter(self)
        self.move(point)

    def target(self, point):
        from .workspace import _workspaces
        self.preview_destination(point)
        return self.drop.resolve(self.dock, point, tuple(_workspaces))

    def preview_destination(self, point):
        self.drop.reveal(point)

    def finish_destination(self, committed):
        self.drop.finish(committed)

    def clear_preview(self):
        self.drop.clear()

    def move(self, point):
        self.dock.move(point - self.hotspot)
        target = self.target(point)
        self.drop.preview(target)
        self.dock.raise_()

    def finish(self, point, *, cancel=False):
        if self._finished:
            return
        self._finished = True
        qt.QApplication.instance().removeEventFilter(self)
        alive = isValid(self.dock) and self.dock in self.workspace.docks
        target = None if cancel or not alive else self.target(point)
        self.clear_preview()
        if isValid(self.dock) and isValid(self.dock.tab_header):
            self.dock.tab_header.releaseMouse()
        self.workspace._window_drag = None
        completed = False
        if target:
            if self.drop.commit(self.dock, target):
                target.workspace._update_drop_target()
                completed = True
        elif alive and not cancel:
            # An incompatible/closing workspace is a rejected destination, not
            # empty desktop space. Do not detach on an invalid drop.
            occupied = workspace_window_at(point)
            hit = qt.QApplication.widgetAt(point)
            if not occupied and (hit is None or hit.window() is self.dock):
                if self.workspace.policy is not None:
                    window = self.workspace.detach_dock(self.dock)
                    if window:
                        window.move(point - self.hotspot)
                        completed = True
                else:
                    completed = True
        if alive and not completed and self.dock.workspace is self.workspace:
            self.workspace.restoreState(self.original_state)
            qt.QDockWidget.setFloating(self.dock, self.original_floating)
            self.dock.setGeometry(self.original_geometry)
            self.dock.show()
            if self.original_active in self.workspace.docks:
                self.original_active.raise_()
                self.workspace._activate(self.original_active)
            self.workspace._update_drop_target()
        self.finish_destination(bool(target and completed and target.workspace is self.workspace.main_workspace))
        focus = self.original_focus
        if (alive and focus is not None and isValid(focus)
                and (not completed or self.dock.isAncestorOf(focus))):
            focus.window().activateWindow()
            focus.setFocus()
        self.deleteLater()

    def eventFilter(self, watched, event):
        if not isValid(self.dock) or self.dock not in self.workspace.docks or self.workspace._closing:
            self.finish(qt.QCursor.pos(), cancel=True)
            return False
        if (event.type() == qt.QEvent.Type.ApplicationDeactivate
                or event.type() == qt.QEvent.Type.Close and watched in (self.dock, self.workspace.window())):
            self.finish(qt.QCursor.pos(), cancel=True)
            return False
        if event.type() == qt.QEvent.Type.MouseMove:
            if not event.buttons() & qt.Qt.MouseButton.LeftButton:
                self.finish(event.globalPosition().toPoint(), cancel=True)
                return True
            self.move(event.globalPosition().toPoint())
            return True
        if event.type() == qt.QEvent.Type.MouseButtonRelease and event.button() == qt.Qt.MouseButton.LeftButton:
            self.finish(event.globalPosition().toPoint())
            return True
        if event.type() == qt.QEvent.Type.KeyPress and event.key() == qt.Qt.Key.Key_Escape:
            self.finish(qt.QCursor.pos(), cancel=True)
            return True
        return False


def register_dock(dock):
    dock.drag_id = uuid4().hex
    _docks[dock.drag_id] = dock


def tab_mime(dock):
    data = qt.QMimeData()
    data.setData(MIME, dock.drag_id.encode('ascii'))
    return data


class WorkspaceDragMixin:
    def begin_window_drag(self, dock, point, origin):
        if self._closing or not self.can_move_tab(dock):
            return
        if self._window_drag is not None:
            self._window_drag.finish(point, cancel=True)
        self._window_drag = DockWindowDrag(self, dock, point, origin)

    def drag_tab(self, dock):
        if not self.can_move_tab(dock):
            return
        drag = qt.QDrag(self)
        drag.setMimeData(tab_mime(dock))
        drag.setPixmap(dock.grab())
        point = dock.mapFromGlobal(qt.QCursor.pos())
        drag.setHotSpot(qt.QPoint(max(0, min(point.x(), dock.width() - 1)),
                                max(0, min(point.y(), dock.height() - 1))))
        # IgnoreAction includes Escape and rejected targets. Ownership stays put;
        # desktop detachment is handled by the explicit window-drag controller.
        drag.exec(qt.Qt.DropAction.MoveAction)
        DropCoordinator.clear()

    def _drop_dock(self, event):
        if not event.mimeData().hasFormat(MIME) or self._closing:
            return None
        key = bytes(event.mimeData().data(MIME)).decode('ascii', errors='ignore')
        dock = _docks.get(key)
        from .drops import eligible
        return dock if dock is not None and eligible(self, dock) else None

    def _drop_location(self, point, moving):
        target = next((dock for dock in self.docks if dock is not moving
                       and not dock.isFloating() and dock.isVisible()
                       and dock.geometry().contains(point)), None)
        if target is None:
            target = self._docked_anchor(excluding=moving)
        rect = target.geometry() if target else self.contentsRect()
        placement, preview = horizontal_drop_location(rect, point)
        return target, placement, preview

    def handle_tab_drop(self, watched, event):
        kind = event.type()
        if kind == qt.QEvent.Type.DragLeave:
            DropCoordinator.clear()
            return False
        if kind not in (qt.QEvent.Type.DragEnter, qt.QEvent.Type.DragMove, qt.QEvent.Type.Drop):
            return False
        dock = self._drop_dock(event)
        if dock is None:
            DropCoordinator.clear()
            return False
        point = watched.mapTo(self, event.position().toPoint())
        coordinator = DropCoordinator(self)
        target = coordinator.resolve(dock, point, (self,), global_point=False)
        if target is None:
            coordinator.clear()
            event.ignore()
            return False
        event.setDropAction(qt.Qt.DropAction.MoveAction)
        event.accept()
        if kind == qt.QEvent.Type.Drop:
            coordinator.clear()
            if not coordinator.commit(dock, target):
                event.ignore()
        else:
            coordinator.preview(target)
        return True

    def dragEnterEvent(self, event):
        if not self.handle_tab_drop(self, event):
            event.ignore()

    def dragMoveEvent(self, event):
        if not self.handle_tab_drop(self, event):
            event.ignore()

    def dragLeaveEvent(self, event):
        DropCoordinator.clear()
        event.accept()

    def dropEvent(self, event):
        if not self.handle_tab_drop(self, event):
            event.ignore()


class NativeWindowDrag(DockWindowDrag):
    """Observe OS title-bar moves without replacing the platform's window dragging."""
    def __init__(self, window, geometry):
        qt.QObject.__init__(self, window)
        self.window = window
        self.workspace = window.workspace
        self.drop = DropCoordinator(self.workspace)
        self.original_geometry = qt.QRect(geometry)
        self._finished = False
        self.timer = qt.QTimer(self)
        self.timer.setInterval(30)
        self.timer.timeout.connect(self.poll)
        qt.QApplication.instance().installEventFilter(self)
        self.timer.start()

    def target(self, point):
        from .workspace import _workspaces
        self.preview_destination(point)
        if self.workspace.docks:
            dock = self.workspace.active_dock or self.workspace.docks[0]
            candidates = (owner for owner in tuple(_workspaces) if owner is not self.workspace)
            target = self.drop.resolve(dock, point, candidates, moving_window=self.window)
            if target and target.workspace._can_adopt_group(self.workspace.docks,
                    anchor=target.anchor, placement=target.placement):
                return target
        return None

    def move(self, point):
        target = self.target(point)
        self.drop.preview(target)

    def poll(self):
        point = qt.QCursor.pos()
        from .workspace_cocoa import left_button_pressed
        if left_button_pressed():
            self.move(point)
        else:
            self.finish(point)

    def finish(self, point, *, cancel=False):
        if self._finished:
            return
        self._finished = True
        self.timer.stop()
        qt.QApplication.instance().removeEventFilter(self)
        target = None if cancel else self.target(point)
        self.clear_preview()
        committed = False
        if target:
            committed = target.workspace.adopt_group(self.workspace.docks, anchor=target.anchor,
                placement=target.placement, before=target.tab_slot[2] if target.tab_slot else None)
        self.finish_destination(committed and target.workspace is self.workspace.main_workspace)
        if cancel or (not committed and workspace_window_at(point, excluding=self.window)):
            self.window._native_drag_blocked = True
            self.window.setGeometry(self.original_geometry)
        self.window._native_drag = None
        self.deleteLater()

    def eventFilter(self, watched, event):
        if event.type() == qt.QEvent.Type.ApplicationDeactivate:
            self.finish(qt.QCursor.pos(), cancel=True)
            return False
        if event.type() == qt.QEvent.Type.KeyPress and event.key() == qt.Qt.Key.Key_Escape:
            self.finish(qt.QCursor.pos(), cancel=True)
            return True
        if event.type() in (qt.QEvent.Type.MouseButtonRelease, qt.QEvent.Type.NonClientAreaMouseButtonRelease):
            if event.button() == qt.Qt.MouseButton.LeftButton:
                self.finish(event.globalPosition().toPoint())
        return False
