"""Plan a dock partition before rebuilding Qt splits and restoring tab groups.

Qt splitDockWidget tabifies instead of splitting an anchor which still belongs
to a native tab group (including some singleton groups). Capture the spatial
partition before removing docks, split its leaves, then restore tabification.
"""
from __future__ import annotations

# ----------------------------------------------------------------------------------------------------------------------
# AUTHORSHIP INFORMATION - THIS FILE BELONGS TO MARC-ANDRE VOYER HELPER FUNCTIONS CODEBASE

__author__ = 'Marc-André Voyer'
__copyright__ = 'Copyright (C) 2020-2026, Marc-André Voyer'
__license__ = "MIT License"
__maintainer__ = 'Marc-André Voyer'
__email__ = 'marcandre.voyer@gmail.com'
__status__ = 'Production'

# ----------------------------------------------------------------------------------------------------------------------

from dataclasses import dataclass, replace
from shiboken6 import isValid
from .. import pyside as qt


@dataclass(frozen=True)
class _TabGroup:
    members: tuple[qt.QDockWidget, ...]
    active: qt.QDockWidget
    rect: qt.QRect


@dataclass(frozen=True)
class _Split:
    axis: qt.Qt.Orientation
    children: tuple[_TabGroup | _Split, ...]


_Layout = _TabGroup | _Split
_RESTORE_MARGIN = 24


def split_at(workspace, moving, anchor, side):
    groups = _capture_groups(workspace, moving)
    target = next(group for group in groups if anchor in group.members)
    tree = _partition(groups)
    tree = _replace_group(tree, target, _split_group(target, moving, side))
    tree = _normalize(tree)
    apply_layout(workspace, tree)


def transfer_layout(source, destination, docks, active, anchor, placement, before):
    """Plan a graft before any dock leaves its original layout."""
    groups = []
    source_tree = _reconcile(source) if source._compact_layout is not None else None
    source_groups = _leaves(source_tree) if source_tree is not None else _capture_groups(source, None)
    for group in source_groups:
        members = tuple(dock for dock in group.members if dock in docks)
        if members:
            selected = group.active if group.active in members else members[0]
            groups.append(replace(group, members=members, active=selected))
    for dock in docks:
        if dock.isFloating():
            groups.append(_TabGroup((dock,), dock, dock.geometry()))
    selected = next(group for group in groups if (active or docks[0]) in group.members)
    active = active or selected.active
    incoming = _partition(groups)
    if source is not destination and destination._compact_layout is not None:
        destination_tree = intended_layout(destination)
        existing = _leaves(destination_tree) if destination_tree is not None else []
    else:
        existing = _capture_groups(destination, docks[0] if source is destination else None)
    if not existing:
        return incoming, active
    tree = _partition(existing)
    target = next(group for group in existing if anchor in group.members)
    if placement == 'tabs':
        index = len(target.members) if before is None else target.members.index(anchor) + int(not before)
        combined = target.members[:index] + selected.members + target.members[index:]
        incoming = _replace_group(incoming, selected, replace(selected, members=combined, active=active))
    else:
        children = (incoming, target) if placement == 'left' else (target, incoming)
        incoming = _Split(qt.Qt.Orientation.Horizontal, children)
    return _normalize(_replace_group(tree, target, incoming)), active


def _capture_groups(workspace, moving):
    """Capture native order/geometry, excluding the pane being repositioned."""
    groups = []
    seen = set()
    for dock in workspace.docks:
        if dock in seen or dock.isFloating():
            continue
        connected = {dock, *workspace.tabifiedDockWidgets(dock)}
        members = [item for item in workspace.docks if item in connected]
        current = None
        for bar in workspace.findChildren(qt.QTabBar):
            if bar.parent() is workspace:
                ordered = [workspace._tab_dock(bar, index) for index in range(bar.count())]
                if set(ordered) == connected:
                    members = ordered
                    current = workspace._tab_dock(bar, bar.currentIndex())
                    break
        seen.update(members)
        visible = current or next((item for item in members if workspace.rect().intersects(item.geometry())), dock)
        rect = qt.QRect(visible.geometry())
        members = tuple(item for item in members if item is not moving)
        if members:
            groups.append(_TabGroup(members, visible if visible in members else members[0], rect))
    return groups


def _partition(groups):
    """Infer horizontal/vertical partitions without mutating live docks."""
    if len(groups) == 1:
        return groups[0]
    for orientation in (qt.Qt.Orientation.Horizontal, qt.Qt.Orientation.Vertical):
        horizontal = orientation == qt.Qt.Orientation.Horizontal
        ordered = sorted(groups, key=lambda group: group.rect.left() if horizontal else group.rect.top())
        for index in range(1, len(ordered)):
            end = max(group.rect.right() if horizontal else group.rect.bottom() for group in ordered[:index])
            start = min(group.rect.left() if horizontal else group.rect.top() for group in ordered[index:])
            if end < start:
                return _Split(orientation, (_partition(ordered[:index]), _partition(ordered[index:])))
    # Hidden/programmatically constructed containers may not yet have useful
    # coordinates. Retain their stable registration order until first layout.
    return _Split(qt.Qt.Orientation.Horizontal, tuple(groups))


def _split_group(target, moving, side):
    rect = target.rect
    left = qt.QRect(rect.left(), rect.top(), max(1, rect.width() // 2), rect.height())
    right = qt.QRect(left.right() + 1, rect.top(), max(1, rect.width() - left.width()), rect.height())
    original = replace(target, rect=right if side == 'left' else left)
    new = _TabGroup((moving,), moving, left if side == 'left' else right)
    return _Split(qt.Qt.Orientation.Horizontal, (new, original) if side == 'left' else (original, new))


def _replace_group(node: _Layout, target: _TabGroup, replacement: _Layout) -> _Layout:
    if node is target:
        return replacement
    if isinstance(node, _TabGroup):
        return node
    return replace(node, children=tuple(_replace_group(child, target, replacement) for child in node.children))


def _normalize(node: _Layout) -> _Layout:
    """Flatten adjacent splits on the same axis, retaining leaf order."""
    if isinstance(node, _TabGroup):
        return node
    children = (_normalize(child) for child in node.children)
    return replace(node, children=tuple(part for child in children
        for part in (child.children if isinstance(child, _Split) and child.axis == node.axis else (child,))))


def _leaves(node: _Layout) -> list[_TabGroup]:
    if isinstance(node, _TabGroup):
        return [node]
    return [leaf for child in node.children for leaf in _leaves(child)]


def apply_layout(workspace, tree):
    """Remove groups, build their split skeleton, then restore tab activation."""
    groups = _leaves(tree)
    for group in groups:
        for dock in group.members:
            workspace.removeDockWidget(dock)
    workspace.addDockWidget(qt.Qt.DockWidgetArea.LeftDockWidgetArea, groups[0].members[0])
    groups[0].members[0].show()
    _build_splits(workspace, tree)
    for group in groups:
        first = group.members[0]
        for dock in group.members:
            if dock is not first:
                workspace.tabifyDockWidget(first, dock)
            dock.show()
        group.active.raise_()


def _build_splits(workspace, node: _Layout):
    if isinstance(node, _TabGroup):
        return
    representatives = [_leaves(child)[0].members[0] for child in node.children]
    for first, second in zip(representatives, representatives[1:]):
        workspace.splitDockWidget(first, second, node.axis)
        second.show()
    for child in node.children:
        _build_splits(workspace, child)
    sizes = []
    for child in node.children:
        rectangles = [leaf.rect for leaf in _leaves(child)]
        extent = qt.QRect(rectangles[0])
        for rectangle in rectangles[1:]:
            extent = extent.united(rectangle)
        sizes.append(max(1, extent.width() if node.axis == qt.Qt.Orientation.Horizontal else extent.height()))
    workspace.resizeDocks(representatives, sizes, node.axis)


def intended_layout(workspace):
    """The live split tree, including groups temporarily shown in one strip."""
    if workspace._compact_layout is not None:
        return _reconcile(workspace)
    groups = _capture_groups(workspace, None)
    return _partition(groups) if groups else None


def split_fits(workspace, docks, anchor):
    if workspace._compact_layout is not None:
        return False
    anchor = anchor or workspace._docked_anchor(excluding=docks[0])
    if anchor is None:
        return True
    current = intended_layout(workspace)
    if current is None:
        return True
    target = next((group for group in _leaves(current) if anchor in group.members), None)
    if target is None:
        return False
    if len(docks) > 1 and docks[0].workspace is not workspace:
        proposed, _ = transfer_layout(docks[0].workspace, workspace, docks, None, anchor, 'right', None)
        return minimum_width(workspace, proposed) <= workspace.contentsRect().width()
    incoming = _TabGroup(tuple(docks), docks[0], qt.QRect())
    need = minimum_width(workspace, target) + minimum_width(workspace, incoming) + _separator(workspace)
    return min(target.rect.width(), workspace.contentsRect().width()) >= need


def _separator(workspace):
    metric = qt.QStyle.PixelMetric.PM_DockWidgetSeparatorExtent
    return max(1, workspace.style().pixelMetric(metric, None, workspace))


def minimum_width(workspace, tree):
    pane = workspace.policy.split_pane_width
    if isinstance(tree, _TabGroup):
        return max(pane, *(dock.minimumSizeHint().width() for dock in tree.members))
    widths = [minimum_width(workspace, child) for child in tree.children]
    return sum(widths) + _separator(workspace) * (len(widths) - 1) if tree.axis == qt.Qt.Orientation.Horizontal else max(widths)


def _reconcile(workspace, joined=(), anchor=None, *, selected=None):
    """Keep group membership while applying real tab order, additions and removals."""
    tree = workspace._compact_layout
    groups = _leaves(tree)
    current = tuple(dock for dock in workspace.docks if not dock.isFloating())
    owners = {dock: index for index, group in enumerate(groups) for dock in group.members if dock in current}
    if anchor in owners:
        owners.update(dict.fromkeys(joined, owners[anchor]))
    # A tab inserted without an explicit anchor joins its nearest visible neighbor.
    for index, dock in enumerate(current):
        if dock not in owners:
            neighbors = (*reversed(current[:index]), *current[index + 1:])
            owners[dock] = next((owners[other] for other in neighbors if other in owners), 0)
    by_group = [[] for _ in groups]
    for dock in current:
        by_group[owners[dock]].append(dock)
    selected = selected or workspace.active_dock
    replacements = {}
    for group, members in zip(groups, by_group):
        if members:
            active = selected if selected in members else group.active if group.active in members else members[0]
            replacements[id(group)] = replace(group, members=tuple(members), active=active)

    def prune(node):
        if isinstance(node, _TabGroup):
            return replacements.get(id(node))
        children = tuple(child for item in node.children if (child := prune(item)) is not None)
        if not children:
            return None
        return children[0] if len(children) == 1 else replace(node, children=children)

    return prune(tree)


def remember_join(workspace, docks, anchor, *, selected=None):
    if workspace._compact_layout is not None:
        workspace._compact_layout = _reconcile(workspace, docks, anchor, selected=selected)


def project_layout(workspace, tree, active):
    """Apply a transferred partition, projecting it first if it exceeds the usable width."""
    margin = _RESTORE_MARGIN if workspace._compact_layout is not None else 0
    if (workspace.policy and workspace.policy.split_pane_width and isinstance(tree, _Split)
            and minimum_width(workspace, tree) + margin > workspace.contentsRect().width()):
        workspace._compact_layout = tree
        tree = _one_strip(tree, active)
    else:
        workspace._compact_layout = None
    apply_layout(workspace, tree)


def _one_strip(tree, active):
    groups = _leaves(tree)
    members = tuple(dock for group in groups for dock in group.members)
    return _TabGroup(members, active if active in members else groups[0].active, qt.QRect())


def refresh_compact_layout(workspace):
    """Fit or restore the existing partition without sending close or transfer signals."""
    if (workspace._in_close or workspace._close_target is not None or workspace._transferring
            or workspace._window_drag is not None or not workspace.isVisible()
            or any(dock.isFloating() for dock in workspace.docks)):
        return
    compact = workspace._compact_layout is not None
    tree = intended_layout(workspace)
    if not isinstance(tree, _Split):
        workspace._compact_layout = None
        return
    width = workspace.contentsRect().width()
    need = minimum_width(workspace, tree)
    active = workspace.active_dock
    if compact and width < need + _RESTORE_MARGIN:
        workspace._compact_layout = tree
        return
    if not compact and width >= need:
        return
    focus = workspace.window().focusWidget()
    bar_focus = isinstance(focus, qt.QTabBar) and focus.parent() is workspace
    pane_focus = focus is not None and any(dock is focus or dock.isAncestorOf(focus) for dock in workspace.docks)
    workspace._compact_layout = None if compact else tree
    workspace._transferring = True
    try:
        apply_layout(workspace, tree if compact else _one_strip(tree, active))
        if active is not None and active in workspace.docks:
            active.raise_()
    finally:
        workspace._transferring = False
    if bar_focus and active is not None:
        from .native_tabs import native_bars
        bar = next((bar for bar in native_bars(workspace) if bar.isVisible()
                    and workspace._tab_dock(bar, bar.currentIndex()) is active), None)
        (bar or active.widget()).setFocus()
    elif (focus is not None and isValid(focus) and workspace.isAncestorOf(focus) and focus.isVisible()
          and (not pane_focus or active is None or active.isAncestorOf(focus))):
        focus.setFocus()
    elif pane_focus and active is not None:
        view = active.widget()
        (view.focusWidget() or view).setFocus()
