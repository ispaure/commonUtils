"""Shared drop eligibility, placement, preview and commit for drag transports."""

# ----------------------------------------------------------------------------------------------------------------------
# AUTHORSHIP INFORMATION - THIS FILE BELONGS TO MARC-ANDRE VOYER HELPER FUNCTIONS CODEBASE

__author__ = 'Marc-André Voyer'
__copyright__ = 'Copyright (C) 2020-2026, Marc-André Voyer'
__license__ = "MIT License"
__maintainer__ = 'Marc-André Voyer'
__email__ = 'marcandre.voyer@gmail.com'
__status__ = 'Production'

# ----------------------------------------------------------------------------------------------------------------------

from typing import NamedTuple
from weakref import ref
from shiboken6 import isValid
from .. import pyside as qt
from .tab_insertion import TabInsertionPreview, insertion_slot
from .native_tabs import dock_map, dock_tabs, native_bars


class DropTarget(NamedTuple):
    workspace: object
    anchor: object
    placement: str
    preview: object
    tab_slot: object = None


def eligible(workspace, dock):
    if (not isValid(workspace) or not isValid(dock) or not isValid(dock.workspace)
            or workspace.closing or dock.workspace.closing or not workspace.isVisible()
            or dock not in dock.workspace.docks or workspace.dock_group != dock.workspace.dock_group):
        return False
    if dock.workspace is not workspace and workspace.policy and workspace.policy.max_tabs is not None:
        if len(workspace.docks) >= workspace.policy.max_tabs:
            return False
    return dock.workspace.can_move_tab(dock, destination=workspace)


class DropCoordinator:
    # Qt MIME events may construct a new coordinator at each mouse move.
    _preview = None

    def __init__(self, source):
        self.source = source
        self.restore_destination = None

    def _under_pointer(self, dock, point, candidates, moving_window):
        # Qt can hit the pane/title bar being dragged. In that case the
        # previously raised destination beneath it still owns the drop.
        hit = qt.QApplication.widgetAt(point)
        host = hit.window() if hit is not None else None
        visible = [owner for owner in candidates if isValid(owner) and owner.isVisible()
                   and not owner.window().isMinimized()
                   and owner.rect().contains(owner.mapFromGlobal(point))]
        if host is not None and host is not moving_window and host is not dock:
            visible = [owner for owner in visible if owner.window() is host
                       and (owner is hit or owner.isAncestorOf(hit))]
        return max(visible, key=lambda owner: getattr(owner.window(), "_workspace_stack_rank", 0), default=None)

    def resolve(self, dock, point, candidates, *, global_point=True, moving_window=None):
        if global_point:
            workspace = self._under_pointer(dock, point, candidates, moving_window)
            candidates = (workspace,) if workspace is not None else ()
        for workspace in candidates:
            if not eligible(workspace, dock):
                continue
            local = workspace.mapFromGlobal(point) if global_point else point
            if not global_point or workspace.rect().contains(local):
                for bar in native_bars(workspace):
                    on_bar = bar.mapFrom(workspace, local)
                    if not bar.isVisible() or not bar.rect().contains(on_bar):
                        continue
                    tabs = dock_tabs(bar, dock_map(workspace.docks))
                    slot = insertion_slot(bar, on_bar)
                    before = next((tab for tab in tabs[slot:] if tab is not None and tab is not dock), None)
                    after = next((tab for tab in reversed(tabs[:slot]) if tab is not None and tab is not dock), None)
                    if (before is not None or after is not None) and workspace.allows_placement((dock,), 'tabs'):
                        return DropTarget(workspace, before or after, 'tabs', None, (bar, slot, before is not None))
                target = DropTarget(workspace, *workspace._drop_location(local, dock))
                return target if workspace.allows_placement((dock,), target.placement, target.anchor) else None
        return None

    def reveal(self, point):
        inside = self.source.main_workspace.window().frameGeometry().contains(point)
        if not inside and self.restore_destination is not None:
            self.finish(False)
        elif inside and self.restore_destination is None:
            self.restore_destination = self.source.reveal_for_drop(point)

    def finish(self, committed):
        restore, self.restore_destination = self.restore_destination, None
        if restore is not None and not committed:
            restore()

    @classmethod
    def _switch_preview(cls, widget):
        previous = cls._preview() if cls._preview is not None else None
        if previous is widget:
            return
        cls._preview = ref(widget) if widget is not None else None
        if previous is not None and isValid(previous):
            if isinstance(previous, TabInsertionPreview):
                previous.clear()
            else:
                previous.hide()

    @classmethod
    def clear(cls):
        cls._switch_preview(None)

    def preview(self, target):
        if target is None or not isValid(target.workspace):
            self.clear()
            return
        workspace = target.workspace
        if target.tab_slot is not None:
            bar, slot, _ = target.tab_slot
            if not isValid(bar):
                self.clear()
                return
            preview = getattr(workspace, '_tab_drop_insertion', None)
            if preview is None or not isValid(preview) or preview.bar is not bar:
                if preview is not None and isValid(preview):
                    preview.deleteLater()
                preview = workspace._tab_drop_insertion = TabInsertionPreview(bar)
            self._switch_preview(preview)
            preview.show_slot(slot)
        else:
            widget = workspace._drop_preview
            self._switch_preview(widget)
            if widget.geometry() != target.preview:
                widget.setGeometry(target.preview)
            if widget.isHidden():
                widget.show()
                widget.raise_()

    @staticmethod
    def commit(dock, target):
        if target is None or not eligible(target.workspace, dock):
            return False
        before = target.tab_slot[2] if target.tab_slot else None
        return target.workspace.adopt(dock, placement=target.placement, anchor=target.anchor, before=before)
