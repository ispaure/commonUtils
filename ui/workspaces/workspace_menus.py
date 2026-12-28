"""Route active view menus to native macOS bars and detached desktop headers."""

# ----------------------------------------------------------------------------------------------------------------------
# AUTHORSHIP INFORMATION - THIS FILE BELONGS TO MARC-ANDRE VOYER HELPER FUNCTIONS CODEBASE

__author__ = 'Marc-André Voyer'
__copyright__ = 'Copyright (C) 2020-2026, Marc-André Voyer'
__license__ = "MIT License"
__maintainer__ = 'Marc-André Voyer'
__email__ = 'marcandre.voyer@gmail.com'
__status__ = 'Production'

# ----------------------------------------------------------------------------------------------------------------------

import sys
from .. import pyside as qt
from shiboken6 import isValid
from ..menu_policy import install_menu_policy, native_menus_enabled


class _MenuContext(qt.QObject):
    """Resync after Qt settles focus/reparenting, without stealing focus."""
    def __init__(self, container):
        super().__init__(container)
        self.container = container
        self.document = None
        self.source = None
        self.pending = False
        self.published_actions = None
        self.redraw_pending = False
        container.installEventFilter(self)
        qt.QApplication.instance().focusChanged.connect(self._focus_changed)
        qt.QApplication.instance().focusWindowChanged.connect(self._focus_window_changed)

    def set_document(self, document):
        self.document = document
        source = document.menuBar() if isinstance(document, qt.QMainWindow) and isValid(document) else None
        if source is not self.source:
            if self.source is not None and isValid(self.source):
                self.source.removeEventFilter(self)
            self.source = source
            if source is not None:
                source.installEventFilter(self)

    def schedule(self):
        if not self.pending:
            self.pending = True
            qt.QTimer.singleShot(0, self, self.refresh)

    def _focus_changed(self, old, current):
        if current is not None and current.window() is self.container:
            self.schedule()

    def _focus_window_changed(self, window):
        # Closing a native popup can return focus to the host without changing
        # its focused QWidget or emitting another WindowActivate. Cocoa skips
        # menu publication while that popup is the focus window.
        if window is not None and window is self.container.windowHandle():
            self.redraw_pending = True
            self.schedule()

    def eventFilter(self, watched, event):
        if ((watched is self.container and event.type() in
             (qt.QEvent.Type.Show, qt.QEvent.Type.WindowActivate)) or
            (watched is self.source and event.type() in
             (qt.QEvent.Type.ActionAdded, qt.QEvent.Type.ActionRemoved, qt.QEvent.Type.ActionChanged))):
            self.redraw_pending = True
            self.schedule()
        return super().eventFilter(watched, event)

    def refresh(self):
        self.pending = False
        if not isValid(self.container):
            return
        provider = getattr(self.container, 'workspace_menu_document', None)
        document = provider() if callable(provider) else self.document
        self.set_document(document)
        _apply_menus(self.container, document)
        bar = self.container.menuBar()
        if sys.platform == 'darwin' and _native() and qt.QApplication.platformName() == 'cocoa':
            # QMenuBar handles ParentChange by rebinding its platform bar to the
            # current top-level QWindow. Embedded readers can create native
            # handles before adoption; refresh that binding after focus settles.
            qt.QCoreApplication.sendEvent(bar, qt.QEvent(qt.QEvent.Type.ParentChange))
            # AppKit can expose the correct NSMenu while still drawing the old
            # bar. Invalidate its display after publication, only for the focused
            # host and only when its context changes or returns to the foreground.
            actions = tuple(bar.actions())
            if qt.QApplication.focusWindow() is self.container.windowHandle():
                if self.redraw_pending or actions != self.published_actions:
                    from .workspace_cocoa import redraw_menu_bar
                    redraw_menu_bar()
                self.published_actions = actions
                self.redraw_pending = False


def _native():
    # Focus changes resync menus often. The installed policy polls the saved
    # setting every 500 ms and on demand, so reuse its answer over a file read.
    if sys.platform != 'darwin':
        return False
    policy = getattr(qt.QApplication.instance(), '_commonutils_menu_policy', None)
    native = getattr(policy, 'native', None)
    # The cached answer belongs to the platform it was read on.
    if native is None or getattr(policy, 'platform', None) != sys.platform:
        return native_menus_enabled()
    return native


def sync_native_menus(container, document=None):
    if not isinstance(container, qt.QMainWindow):
        return
    install_menu_policy()
    provider = getattr(container, 'workspace_menu_document', None)
    if callable(provider):
        document = provider()
    context = getattr(container, '_workspace_menu_context', None)
    if context is None:
        context = container._workspace_menu_context = _MenuContext(container)
    context.set_document(document)
    _apply_menus(container, document)
    context.schedule()


def use_tab_menu(document):
    """Keep a document's menu bar in its pane on desktops with in-window menus."""
    if sys.platform != 'darwin' and isinstance(document, qt.QMainWindow):
        bar = document.menuBar()
        bar._workspace_tab_menu = True
        bar.setNativeMenuBar(False)
        bar.setVisible(bool(bar.actions()))


def _apply_menus(container, document=None):
    if not isinstance(container, qt.QMainWindow):
        return
    native = _native()
    source = document.menuBar() if isinstance(document, qt.QMainWindow) and isValid(document) else None
    if source is not None and getattr(source, '_workspace_tab_menu', False):
        source.setVisible(bool(source.actions()))
        source = None
    # Attached views keep their in-page menus on Windows/Linux. Detached
    # containers expose the active document's menus in their own header.
    if (not native and not getattr(container, 'workspace_publish_menus', False)
            and not getattr(getattr(container, 'workspace', None), 'is_detached', False)):
        bar = container.menuBar()
        if hasattr(container, '_workspace_base_menus'):
            actions = [a for a in container._workspace_base_menus if isValid(a)]
            if bar.actions() != actions:
                for action in bar.actions():
                    bar.removeAction(action)
                for action in actions:
                    bar.addAction(action)
        bar.setNativeMenuBar(False)
        bar.setVisible(bool(bar.actions()))
        if source is not None:
            source._workspace_menu_source = True
            source.setNativeMenuBar(False)
            source.show()
        return
    bar = container.menuBar()
    if not hasattr(container, '_workspace_base_menus'):
        container._workspace_base_menus = list(bar.actions())
    actions = container._workspace_base_menus
    if source is not None:
        source._workspace_menu_source = True
        source.setNativeMenuBar(False)
        source.hide()
        # PySide can transfer a QMenu wrapper's ownership to menuAction().
        # Retain these wrappers with the original bar, across tab switches and
        # container destruction, so accessing action.menu() cannot delete it.
        source._workspace_menu_actions = source.actions()
        actions = source._workspace_menu_actions
    extras = getattr(container, 'workspace_menu_actions', ())
    actions = list(dict.fromkeys(action for action in [*extras, *actions] if isValid(action)))
    changed = bar.actions() != actions
    native_changed = bar.isNativeMenuBar() != native
    if native_changed or changed:
        if native:
            bar.setNativeMenuBar(False)
        for action in bar.actions():
            bar.removeAction(action)
        bar.setNativeMenuBar(native)
        for action in actions:
            bar.addAction(action)
    bar.setVisible(bool(bar.actions()))
