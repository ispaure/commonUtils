"""Read Qt's native dock-tab identities without changing Qt-owned tab data."""

from shiboken6 import getCppPointer, isValid

from .. import pyside as qt


def native_bars(workspace):
    return workspace.findChildren(qt.QTabBar, options=qt.Qt.FindChildOption.FindDirectChildrenOnly)


def dock_id(dock):
    return getCppPointer(dock)[0]


def dock_map(docks):
    # Snapshot only. Qt can replace bars or reuse addresses after a layout change.
    return {dock_id(dock): dock for dock in docks if isValid(dock)}


def dock_at(bar, index, identities):
    if not isValid(bar) or not 0 <= index < bar.count():
        return None
    # QMainWindow uses opaque integer identities in its own QTabBars. Fail
    # closed for unknown data, including ordinary application tab bars.
    identity = bar.tabData(index)
    return identities.get(identity) if type(identity) is int else None


def dock_tabs(bar, identities):
    return tuple(dock_at(bar, index, identities) for index in range(bar.count()))


def contains_dock(bar, identity):
    return any(bar.tabData(index) == identity for index in range(bar.count()))


def has_unselected_dock(bar, identity):
    return bar.tabData(bar.currentIndex()) != identity and contains_dock(bar, identity)
