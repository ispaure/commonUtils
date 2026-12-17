"""Commands shared by primary dock tabs and feature-scoped tab groups."""

import sys

from shiboken6 import isValid

from .. import pyside as qt


CLOSE_TAB = 'Close Tab'
CLOSE_OTHERS = 'Close Others'
CLOSE_GROUP = 'Close All in Group'


def add_tab_action(menu, label, callback, *, enabled=True):
    action = menu.addAction(label)
    action.setEnabled(enabled)
    action.triggered.connect(lambda checked=False: callback())
    return action


def populate_scoped_menu(menu, controller, view, close, *, closable, merge=False):
    """Bind actions to the clicked view and resolve its live membership on use."""
    group = controller.group_for(view)
    if group is None:
        return

    def close_tabs(keep):
        current = controller.group_for(view)
        if current is None:
            return
        for tab in [current.widget(index) for index in range(current.count())]:
            if tab is not keep and (not closable(tab) or not close(tab)):
                break

    add_tab_action(menu, CLOSE_TAB, lambda: closable(view) and close(view), enabled=closable(view))
    if group.count() > 1:
        tabs = [group.widget(index) for index in range(group.count())]
        add_tab_action(menu, CLOSE_OTHERS, lambda: close_tabs(view),
                       enabled=all(closable(tab) for tab in tabs if tab is not view))
    add_tab_action(menu, CLOSE_GROUP, lambda: close_tabs(None),
                   enabled=all(closable(group.widget(index)) for index in range(group.count())))

    for side in ('left', 'right'):
        if controller.can_move(view, group, side):
            add_tab_action(menu, f'Split {side.title()}',
                           lambda side=side: controller.move(view, controller.group_for(view), side))
    destinations = [(number, target) for number, target in enumerate(controller.groups, 1)
                    if target is not group and controller.can_move(view, target)]
    if destinations:
        submenu = menu.addMenu('Move to Group')
        for number, target in destinations:
            add_tab_action(submenu, str(number), lambda target=target: controller.move(view, target))
    if merge and len(controller.groups) > 1:
        add_tab_action(menu, 'Merge Group', lambda: controller.merge(controller.group_for(view)))


def focus_tab_page(page, reason):
    """Restore the page's remembered child without changing its caret or selection."""
    if page is None or not isValid(page):
        return
    target = page.focusWidget()
    if target is None or not target.isVisibleTo(page) or not target.isEnabled():
        target = page.focusProxy() or page
    if target.focusPolicy() != qt.Qt.FocusPolicy.NoFocus:
        target.setFocus(reason)


class _TabCycler(qt.QObject):
    def eventFilter(self, watched, event):
        kind = event.type()
        if kind not in (qt.QEvent.Type.ShortcutOverride, qt.QEvent.Type.KeyPress):
            return False
        key = event.key()
        if key not in (qt.Qt.Key.Key_Tab, qt.Qt.Key.Key_Backtab):
            return False
        # Qt swaps Control and Meta on macOS. This is physical Control+Tab.
        control = qt.Qt.KeyboardModifier.MetaModifier if sys.platform == 'darwin' else qt.Qt.KeyboardModifier.ControlModifier
        shift = qt.Qt.KeyboardModifier.ShiftModifier
        if event.modifiers() not in (control, control | shift):
            return False
        if not isinstance(watched, qt.QWidget):
            return False

        widget = watched
        while widget is not None:
            cycle = getattr(widget, '_workspace_tab_cycle', None)
            if cycle is not None:
                step = -1 if key == qt.Qt.Key.Key_Backtab or event.modifiers() & shift else 1
                if cycle(watched, step, preview=kind == qt.QEvent.Type.ShortcutOverride):
                    event.accept()
                    return True
                # The focused group has priority even when it has only one tab.
                return False
            if widget.isWindow():
                break
            widget = widget.parentWidget()
        return False


def install_tab_cycling(widget, callback):
    widget._workspace_tab_cycle = callback
    app = qt.QApplication.instance()
    if not hasattr(app, '_workspace_tab_cycler'):
        app._workspace_tab_cycler = _TabCycler(app)
        app.installEventFilter(app._workspace_tab_cycler)


def leaves_tab_strip(strip, point):
    """Allow small pointer drift past the strip while the user reorders a tab."""
    margin = max(2, qt.QApplication.startDragDistance() // 2)
    return not strip.rect().adjusted(0, -margin, 0, margin).contains(point)
