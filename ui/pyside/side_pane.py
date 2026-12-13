"""Side panes that open at their content's width and keep the width a person drags."""

# ----------------------------------------------------------------------------------------------------------------------
# AUTHORSHIP INFORMATION - THIS FILE BELONGS TO MARC-ANDRE VOYER HELPER FUNCTIONS CODEBASE

__author__ = 'Marc-André Voyer'
__copyright__ = 'Copyright (C) 2026, Marc-André Voyer'
__license__ = "MIT License"
__maintainer__ = 'Marc-André Voyer'
__email__ = 'marcandre.voyer@gmail.com'
__status__ = 'Production'

# ----------------------------------------------------------------------------------------------------------------------

import json
import logging
from pathlib import Path

from . import QEvent, QLayout, QObject, QSplitter, Qt, QTimer

MAX_WIDTH = 4000


class PaneWidthStore:
    """Remember dragged side-pane widths as logical pixels in one small JSON file."""

    def __init__(self, path):
        self.path = Path(path)
        self._widths = None

    def _read(self):
        if self._widths is None:
            try:
                data = json.loads(self.path.read_text(encoding='utf-8'))
            except FileNotFoundError:
                data = {}
            except (OSError, ValueError, UnicodeError) as error:
                logging.warning('Cannot read side pane widths at %s: %s', self.path, error)
                data = {}
            self._widths = {key: value for key, value in data.items()
                            if isinstance(key, str) and type(value) is int and 0 < value <= MAX_WIDTH} \
                if isinstance(data, dict) else {}
        return self._widths

    def load(self, key):
        return self._read().get(key)

    def save(self, key, width):
        widths = self._read()
        if width is None:
            if widths.pop(key, None) is None:
                return
        elif widths.get(key) == width:
            return
        else:
            widths[key] = int(width)
        from ...persistence.atomic import atomic_write_json
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            atomic_write_json(self.path, widths, max_bytes=64 * 1024)
        except (OSError, ValueError) as error:
            logging.warning('Cannot save side pane widths at %s: %s', self.path, error)


class SidePaneWidth(QObject):
    """Size one side pane to ``natural()`` until the person drags its edge.

    Automatic panes follow ``natural()`` as the window, font or content changes,
    and the neighbouring content takes the rest. A drag switches the pane to the
    dragged width in logical pixels: it then keeps that width as the window grows
    or shrinks (Qt clamps it to the neighbours' minimums without forgetting it).
    Double-clicking the edge returns it to automatic. With ``store`` and ``key``
    the dragged width is saved when the drag ends and restored next time.

    Use :func:`fit_splitter_side` or :func:`fit_dock_side` rather than this class.
    """

    def __init__(self, pane, container, natural, *, store=None, key=None):
        super().__init__(pane)
        self.pane, self.container, self.natural = pane, container, natural
        self.store, self.key = store, key
        self.user_width = store.load(key) if store is not None and key else None
        self._dragging = False
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(0)
        self._timer.timeout.connect(self.apply)
        # Splitters report every step of a drag; save once it settles.
        self._save_timer = QTimer(self)
        self._save_timer.setSingleShot(True)
        self._save_timer.setInterval(400)
        self._save_timer.timeout.connect(self._save)
        container.installEventFilter(self)
        pane.installEventFilter(self)
        self.schedule()

    @property
    def user_sized(self):
        return self.user_width is not None

    def target_width(self):
        if self.user_width is not None:
            return self.user_width
        return max(1, int(self.natural()))

    def set_user_width(self, width, *, save=True):
        """Pin a pixel width (``None`` returns the pane to its natural width)."""
        self.user_width = None if width is None else max(1, min(int(width), MAX_WIDTH))
        if save:
            self._save()
        self.schedule()

    def _save(self):
        self._save_timer.stop()
        if self.store is not None and self.key:
            self.store.save(self.key, self.user_width)

    def reset(self):
        self.set_user_width(None)

    def schedule(self):
        if not self._dragging:
            self._timer.start()

    def apply(self):
        from shiboken6 import isValid
        if self._dragging or not isValid(self.container) or not self.pane.isVisible():
            return
        width = self.target_width()
        if self.current_width() != width:
            self.place(width)

    def eventFilter(self, watched, event):
        kind = event.type()
        if watched is self.container and kind in (QEvent.Type.Resize, QEvent.Type.Show):
            self.schedule()
        elif watched is self.container and kind == QEvent.Type.LayoutRequest and self.user_width is None:
            # A child's size hint changed (text, font, tabs): the natural width may have too.
            self.schedule()
        elif watched is self.pane and kind in (QEvent.Type.Show, QEvent.Type.FontChange,
                                               QEvent.Type.StyleChange, QEvent.Type.LayoutRequest):
            if self.user_width is None:
                self.schedule()
        elif watched is self.pane and kind == QEvent.Type.Hide and self._save_timer.isActive():
            self._save()
        return False

    def _drag_started(self):
        self._dragging = True
        self._timer.stop()
        self._start_width = self.current_width()

    def _drag_finished(self):
        if not self._dragging:
            return
        self._dragging = False
        width = self.current_width()
        if width != self._start_width:
            self.set_user_width(width)

    # Subclasses supply the geometry.
    def current_width(self):
        raise NotImplementedError

    def place(self, width):
        raise NotImplementedError


class _SplitterSide(SidePaneWidth):
    def __init__(self, splitter, index, natural, **options):
        self.index = index
        super().__init__(splitter.widget(index), splitter, natural, **options)
        self.splitter = splitter
        splitter.setStretchFactor(index, 0)
        splitter.splitterMoved.connect(self._moved)
        # Handle 0 is never shown; the pane's edges are its own handle and the next one.
        self.handles = [splitter.handle(i) for i in (index, index + 1) if 0 < i < splitter.count()]
        for handle in self.handles:
            handle.installEventFilter(self)

    def _moved(self, _position, handle):
        # Qt reports only a person's moves here, never setSizes.
        if handle in (self.index, self.index + 1):
            self._timer.stop()
            self.user_width = max(1, self.current_width())
            self._save_timer.start()

    def current_width(self):
        return self.splitter.sizes()[self.index]

    def place(self, width):
        sizes = self.splitter.sizes()
        if not any(sizes):
            return
        neighbour = self._neighbour(sizes)
        if neighbour is None:
            return
        width = min(width, sizes[self.index] + sizes[neighbour] - 1)
        sizes[neighbour] += sizes[self.index] - width
        sizes[self.index] = width
        self.splitter.setSizes(sizes)

    def _neighbour(self, sizes):
        """The visible pane with the most stretch takes up the difference."""
        candidates = [i for i in range(len(sizes)) if i != self.index and sizes[i] > 0
                      and not self.splitter.widget(i).isHidden()]
        if not candidates:
            return None
        def stretch(i):
            policy = self.splitter.widget(i).sizePolicy()
            return (policy.horizontalStretch() if self.splitter.orientation() == Qt.Orientation.Horizontal
                    else policy.verticalStretch(), -abs(i - self.index))
        return max(candidates, key=stretch)

    def eventFilter(self, watched, event):
        if watched in self.handles:
            kind = event.type()
            if event.type() == QEvent.Type.MouseButtonDblClick:
                self.reset()
                return True
            return False
        return super().eventFilter(watched, event)


class _DockSide(SidePaneWidth):
    def __init__(self, window, dock, opposite, natural, **options):
        self.window, self.dock, self.opposite = window, dock, opposite
        for pane in (dock, opposite):
            # Qt gives dock layouts SetMinAndMaxSize, which writes the content's
            # current minimum onto the dock as an explicit minimum, and the dock's
            # next minimum includes it. A momentarily wide row (controls swapping
            # visibility) then ratchets the column wider for good. The default
            # constraint keeps the dock's minimum live from its content.
            layout = pane.layout()
            if layout is not None and layout.sizeConstraint() == QLayout.SizeConstraint.SetMinAndMaxSize:
                layout.setSizeConstraint(QLayout.SizeConstraint.SetDefaultConstraint)
        super().__init__(dock, window, natural, **options)

    def current_width(self):
        return self.dock.width()

    def place(self, width):
        # A lone dock cannot be resized; the dock across the separator gives way.
        total = self.dock.width() + self.opposite.width()
        width = min(width, total - 1)
        self.window.resizeDocks([self.dock, self.opposite], [width, total - width], Qt.Orientation.Horizontal)

    def eventFilter(self, watched, event):
        if watched is self.window:
            kind = event.type()
            # A main window only receives these on its dock separators: every
            # other point belongs to a child widget.
            if kind == QEvent.Type.MouseButtonDblClick and self.window.childAt(event.position().toPoint()) is None:
                self.reset()
                return True
            if kind == QEvent.Type.MouseButtonPress and event.button() == Qt.MouseButton.LeftButton:
                self._drag_started()
            elif kind == QEvent.Type.MouseButtonRelease and event.button() == Qt.MouseButton.LeftButton:
                self._drag_finished()
        return super().eventFilter(watched, event)


def fit_splitter_side(splitter: QSplitter, index, natural, *, store=None, key=None) -> SidePaneWidth:
    """Keep ``splitter.widget(index)`` at ``natural()`` pixels until it is dragged.

    ``natural`` is a callable returning the logical pixel width the pane's own
    controls need (a tab row, a filter field). It is called again on resize,
    font and layout changes while the pane is automatic.
    """
    return _SplitterSide(splitter, index, natural, store=store, key=key)


def fit_dock_side(window, dock, opposite, natural, *, store=None, key=None) -> SidePaneWidth:
    """Keep a ``QMainWindow`` dock column at ``natural()`` pixels until its separator is dragged.

    ``opposite`` is the dock across that separator; it takes up the difference.
    """
    return _DockSide(window, dock, opposite, natural, store=store, key=key)
