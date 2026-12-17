"""Opt-in serialization of admitted workspace views, independent of document storage."""

from copy import deepcopy
from hashlib import sha256
from uuid import uuid4

from shiboken6 import isValid

from ...persistence.workspace_topology import groups, validate
from .. import pyside as qt
from .workspace_layout import _leaves, _normalize, _Split, _TabGroup, apply_layout, intended_layout


def _screen_key(screen):
    return sha256(screen.name().encode()).hexdigest()[:32]


def _placement(window):
    screen = window.screen()
    return dict(screen=_screen_key(screen), available=list(screen.availableGeometry().getRect()),
                frame=list(window.frameGeometry().getRect()), dpi=round(screen.logicalDotsPerInch()))


def fit_frame(placement, available):
    """Map a saved frame into today's logical work area, including a rotated or replaced display."""
    old = qt.QRect(*placement['available'])
    frame = qt.QRect(*placement['frame'])
    def fit(start, size, origin, extent, new_origin, new_extent, minimum):
        length = min(new_extent, max(minimum, round(size * new_extent / extent)))
        offset = round((start - origin) * new_extent / extent)
        return new_origin + max(0, min(offset, new_extent - length)), length
    x, w = fit(frame.x(), frame.width(), old.x(), old.width(), available.x(), available.width(), 320)
    y, h = fit(frame.y(), frame.height(), old.y(), old.height(), available.y(), available.height(), 220)
    return qt.QRect(x, y, w, h)


def capture(main, identify):
    """identify(view) returns two opaque IDs or None to omit a view entirely."""
    assigned_groups = set()
    def snapshot(workspace, placement):
        waiting = getattr(workspace, '_checkpoint_measurement', None)
        if (waiting is not None and waiting.matches()
                and all(identify(dock.widget()) == (key, waiting.resources[key])
                        for key, dock in waiting.docks.items())):
            assigned_groups.update(g['group'] for g in groups(waiting.row['tree']))
            return deepcopy(waiting.row)

        def encode(node):
            if isinstance(node, _TabGroup):
                admitted = [(dock, ids) for dock in node.members if (ids := identify(dock.widget())) is not None]
                if not admitted:
                    return None
                tabs = [dict(view=view, resource=resource) for _, (view, resource) in admitted]
                active = next((ids[0] for dock, ids in admitted if dock is node.active), tabs[0]['view'])
                remembered = (getattr(dock, '_checkpoint_group', None) for dock, _ in admitted)
                group_id = next((key for key in remembered if key and key not in assigned_groups), None) or uuid4().hex
                assigned_groups.add(group_id)
                for dock, _ in admitted:
                    dock._checkpoint_group = group_id
                return dict(group=group_id, active=active, tabs=tabs)
            axis = 'x' if node.axis == qt.Qt.Orientation.Horizontal else 'y'
            children, sizes = [], []
            for child in node.children:
                encoded = encode(child)
                if encoded is not None:
                    children.append(encoded)
                    rect = qt.QRect()
                    for leaf in _leaves(child):
                        rect = rect.united(leaf.rect)
                    sizes.append(max(1, rect.width() if axis == 'x' else rect.height()))
            if len(children) < 2:
                return next(iter(children), None)
            return dict(axis=axis, children=children, sizes=sizes)

        tree = intended_layout(workspace)
        tree = encode(_normalize(tree)) if tree is not None else None
        active = identify(workspace.active_view) if workspace.active_view is not None else None
        group = next((g for g in groups(tree) if active and any(t['view'] == active[0] for t in g['tabs'])),
                     next(groups(tree), None))
        return dict(tree=tree, active_group=group['group'] if group else None, placement=placement)

    windows = [snapshot(main, None)]
    for window in main.detached_windows:
        if isValid(window) and window.workspace.docks:
            row = snapshot(window.workspace, _placement(window))
            if row['tree'] is not None:
                windows.append(row)
    document = dict(version=1, windows=windows)
    validate(document)
    return document


def _dock_tree(node, docks, rect):
    if 'tabs' in node:
        members = tuple(docks[t['view']] for t in node['tabs'] if t['view'] in docks)
        if members:
            return _TabGroup(members, docks.get(node['active'], members[0]), rect)
        return None
    horizontal = node['axis'] == 'x'
    axis = qt.Qt.Orientation.Horizontal if horizontal else qt.Qt.Orientation.Vertical
    span = rect.width() if horizontal else rect.height()
    children = []
    start = total = 0
    denominator = sum(node['sizes'])
    for child, weight in zip(node['children'], node['sizes']):
        total += weight
        end = round(span * total / denominator)
        part = (qt.QRect(rect.x() + start, rect.y(), max(1, end - start), rect.height()) if horizontal
                else qt.QRect(rect.x(), rect.y() + start, rect.width(), max(1, end - start)))
        branch = _dock_tree(child, docks, part)
        if branch is not None:
            children.append(branch)
        start = end
    return _Split(axis, tuple(children)) if len(children) > 1 else next(iter(children), None)


class _FirstMeasurement(qt.QObject):
    """Keep hidden startup geometry until the host receives its first usable viewport."""

    def __init__(self, workspace, row, docks):
        super().__init__(workspace)
        self.workspace, self.row, self.docks = workspace, row, docks
        self.resources = {t['view']: t['resource'] for group in groups(row['tree']) for t in group['tabs']}
        self.order = tuple(workspace.docks)
        self.companions = {d: set(workspace.tabifiedDockWidgets(d)) for d in self.order}
        workspace._checkpoint_measurement = self
        workspace.installEventFilter(self)

    def matches(self):
        return (tuple(self.workspace.docks) == self.order and
                all(set(self.workspace.tabifiedDockWidgets(d)) == peers for d, peers in self.companions.items()))

    def eventFilter(self, watched, event):
        if event.type() == qt.QEvent.Type.Show:
            # Set proportions using the actual layout allocation. Never move a dock
            # back into a group after a transfer or a close.
            if self.matches():
                watched.layout().activate()
                _resize_tree(watched, self.row['tree'], self.docks, watched.size())
            watched.removeEventFilter(self)
            watched._checkpoint_measurement = None
            self.deleteLater()
        return False


def _resize_tree(workspace, node, docks, size):
    if node is None or 'tabs' in node:
        return
    horizontal = node['axis'] == 'x'
    axis = qt.Qt.Orientation.Horizontal if horizontal else qt.Qt.Orientation.Vertical
    extent = size.width() if horizontal else size.height()
    representatives, sizes = [], []
    for child, weight in zip(node['children'], node['sizes']):
        dock = next((docks[t['view']] for group in groups(child) for t in group['tabs'] if t['view'] in docks), None)
        if dock is not None:
            length = max(1, round(weight * extent / sum(node['sizes'])))
            representatives.append(dock)
            sizes.append(length)
            child_size = qt.QSize(length, size.height()) if horizontal else qt.QSize(size.width(), length)
            _resize_tree(workspace, child, docks, child_size)
    if len(representatives) > 1:
        workspace.resizeDocks(representatives, sizes, axis)


def restore(main, document, open_view, *, detached=True):
    """Restore into an empty host. open_view(workspace, view_id, resource_id) returns its dock or None."""
    validate(document)
    if main.all_docks:
        raise ValueError('Workspace restore requires an empty host')
    windows = deepcopy(document['windows'])
    if not detached and len(windows) > 1:
        primary = windows[0]
        extra = [tab for row in windows[1:] for g in groups(row['tree']) for tab in g['tabs']]
        if primary['tree'] is None:
            key = uuid4().hex
            primary.update(tree=dict(group=key, active=None, tabs=[]), active_group=key)
        group = next(g for g in groups(primary['tree']) if g['group'] == primary['active_group'])
        group['tabs'].extend(extra)
        if extra and group['active'] is None:
            group['active'] = extra[0]['view']
        windows = [primary]

    missing = set()
    for row in windows:
        placement = row['placement']
        workspace = main
        if placement:
            window = main.create_detached_window()
            workspace = window.workspace
            screen = next((s for s in qt.QApplication.screens() if _screen_key(s) == placement['screen']),
                          main.screen())
            frame = fit_frame(placement, screen.availableGeometry())
            window.resize(frame.size())
            window.move(frame.topLeft())
        docks = {}
        for group in groups(row['tree']):
            for tab in group['tabs']:
                key = tab['view']
                dock = open_view(workspace, key, tab['resource'])
                if dock is None:
                    missing.add(key)
                else:
                    dock._checkpoint_group = group['group']
                    docks[key] = dock
        if docks:
            if placement:
                window.show()
                # Frame margins are supplied by the native window system after mapping.
                margins = window.windowHandle().frameMargins()
                window.resize(max(1, frame.width() - margins.left() - margins.right()),
                              max(1, frame.height() - margins.top() - margins.bottom()))
                window.move(frame.topLeft())
            workspace.layout().activate()
            tree = _dock_tree(row['tree'], docks, workspace.rect())
            apply_layout(workspace, tree)
            if not workspace.isVisible() and not missing:
                _FirstMeasurement(workspace, row, docks)
            group = next(g for g in groups(row['tree']) if g['group'] == row['active_group'])
            active = docks.get(group['active'])
            if active is not None:
                active.raise_()
                workspace._activate(active)
        elif placement:
            window.deleteLater()
    return missing
