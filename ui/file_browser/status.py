"""Path-free indexing presentation shared by standalone and workspace browsers."""

# ----------------------------------------------------------------------------------------------------------------------
# AUTHORSHIP INFORMATION - THIS FILE BELONGS TO MARC-ANDRE VOYER HELPER FUNCTIONS CODEBASE

__author__ = 'Marc-André Voyer'
__copyright__ = 'Copyright (C) 2020-2026, Marc-André Voyer'
__license__ = "MIT License"
__maintainer__ = 'Marc-André Voyer'
__email__ = 'marcandre.voyer@gmail.com'
__status__ = 'Production'

# ----------------------------------------------------------------------------------------------------------------------

import re
from threading import RLock
from time import monotonic
from .. import pyside as qt
from ..appearance.status_line import StatusLine, StatusBarRow, install_status_row


def format_duration(seconds):
    """Compact elapsed time, retaining seconds even for hour-long operations."""
    hours, remainder = divmod(max(0, int(seconds)), 3600)
    minutes, seconds = divmod(remainder, 60)
    if hours:
        return f'{hours}h {minutes:02d}m {seconds:02d}s'
    if minutes:
        return f'{minutes}m {seconds:02d}s'
    return f'{seconds}s'


def indexing_phase(message):
    """Never expose scanner-supplied paths or errors in the shared status line."""
    if message.startswith('Optimizing '):
        return 'Optimizing saved index'
    if message.startswith('Preparing '):
        return 'Preparing file index'
    if message == 'Queued for indexing':
        return message
    if message.startswith('Waiting '):
        return 'Waiting for index writer'
    if message.startswith('Loading '):
        return 'Loading saved sizes'
    if message.startswith('Using recently '):
        return 'Reusing saved index'
    if message.startswith('Checking '):
        return 'Checking indexed files'
    if message.startswith('Reusing '):
        return 'Reusing saved index'
    if message == 'Saved progressive folder totals' or message.startswith('Saving '):
        return 'Saving folder sizes'
    return 'Indexing files'


_COUNTER = re.compile(r'(?:[\d,]+ (?:saved entries|processed this run|entries/s|entries in this folder)'
                      r'|(?:\d+h )?(?:\d+m )?\d+s elapsed)\Z')


def private_status(message):
    """Also protect direct progress publishers using the older path-bearing API."""
    if message.startswith(('Indexing ', 'Checking ', 'Reusing ')) and not message.startswith('Indexing paused'):
        parts = message.split(' · ')
        counters = [part for part in parts[1:] if _COUNTER.fullmatch(part)]
        return ' · '.join([indexing_phase(parts[0])] + counters)
    return message


class IndexProgress:
    """Thread-safe counters; GUI ticks keep elapsed time live during long SQL work.

    Processed counts include both discovery and validation metadata operations,
    and never fall back to zero when switching phases. Speed is the run average.
    """
    def __init__(self, started_at=None):
        self.started_at = monotonic() if started_at is None else started_at
        self.phase = 'Waiting for index writer'
        self.saved_entries = 0
        self.counts = {}
        self.lock = RLock()

    def update(self, done, message, *, saved_entries=None):
        with self.lock:
            self.phase = indexing_phase(message)
            if self.phase in ('Indexing files', 'Checking indexed files'):
                self.counts[self.phase] = max(done, self.counts.get(self.phase, 0))
            if saved_entries is not None:
                self.saved_entries = saved_entries

    def render(self, now=None):
        with self.lock:
            elapsed = (monotonic() if now is None else now) - self.started_at
            processed = sum(self.counts.values())
            return (f'File index · {self.saved_entries:,} saved entries'
                    f' · {processed:,} processed this run · {processed / max(.1, elapsed):,.0f} entries/s'
                    f' · {format_duration(elapsed)} elapsed · {self.phase}')


class IndexActivityBar(qt.QProgressBar):
    """Indeterminate activity: a blue track with a moving soft highlight.

    Retains QProgressBar's busy range/accessibility API. The highlight signals
    activity, rather than claiming a known percentage. Hidden bars stop ticking.
    """
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setRange(0, 0)
        self.setTextVisible(False)
        self.setFixedSize(140, 14)
        self.setStyleSheet('QProgressBar { min-height: 0px; }')
        self.setAccessibleName('File index activity, total work unknown')
        self.setToolTip('Index work is in progress; the total is not yet known')
        self._started_at = monotonic()
        self._animation = qt.QTimer(self)
        self._animation.setInterval(40)
        self._animation.timeout.connect(self.update)

    def showEvent(self, event):
        super().showEvent(event)
        self._started_at = monotonic()
        self._animation.start()

    def hideEvent(self, event):
        self._animation.stop()
        super().hideEvent(event)

    def paintEvent(self, event):
        painter = qt.QPainter(self)
        painter.setRenderHint(qt.QPainter.RenderHint.Antialiasing)
        rect = qt.QRectF(self.contentsRect())
        shape = qt.QPainterPath()
        shape.addRoundedRect(rect, rect.height() / 2, rect.height() / 2)
        painter.fillPath(shape, self.palette().color(qt.QPalette.ColorRole.Highlight))
        painter.setClipPath(shape)
        band = rect.width() * .55
        phase = ((monotonic() - self._started_at) / 1.4) % 1
        start = rect.left() - band + (rect.width() + band) * phase
        gradient = qt.QLinearGradient(start, 0, start + band, 0)
        gradient.setColorAt(0, qt.QColor(255, 255, 255, 0))
        gradient.setColorAt(.5, qt.QColor(255, 255, 255, 125))
        gradient.setColorAt(1, qt.QColor(255, 255, 255, 0))
        painter.fillRect(rect, gradient)
        painter.end()


class IndexStatusLabel(StatusLine):
    def __init__(self, parent=None):
        super().__init__(parent=parent)
        self.setContentsMargins(0, 0, 0, 0)


class WorkspaceIndexStatus(qt.QObject):
    """A workspace owns one status line, even with multiple visible browser tabs.

    ``window`` supplies the full-width status bar and defaults to the workspace.
    Subclasses can mirror other hosts by overriding ``_entries`` and ``_active``.
    """
    def __init__(self, workspace, *, window=None):
        super().__init__(workspace)
        self.workspace = workspace
        self.connected = set()
        self._connections = {}
        self.label = IndexStatusLabel()
        self.label.setAccessibleName('Workspace indexing status')
        self.row = install_status_row(window if window is not None else workspace,
                                      StatusBarRow(message=self.label))
        self.refresh_button = qt.QPushButton('Refresh index')
        self.refresh_button.setToolTip('Check all files and saved sizes below the current folder')
        self.refresh_button.clicked.connect(self._refresh_index)
        self.details_button = qt.QPushButton('Index details…')
        self.details_button.setToolTip('Show saved scan errors and unfinished folders for the active tab')
        self.details_button.clicked.connect(self._index_details)
        self.activity = self.row.add_activity(IndexActivityBar())
        self.row.add_control(self.details_button)
        self.row.add_control(self.refresh_button)
        self._connect_host()

    def _connect_host(self):
        self.workspace.active_changed.connect(self.refresh)
        self.workspace.tabs_changed.connect(self.refresh)

    def _entries(self):
        """Yield ``(view, floating, dock)``; a floating view keeps its own status row."""
        for dock in self.workspace.docks:
            yield dock.widget(), dock.isFloating(), dock

    def _active(self):
        return self.workspace.active_view

    def _forget(self, browser):
        self.connected.discard(browser)
        self._connections.pop(browser, None)

    def _refresh_index(self):
        browser = getattr(self._active(), 'file_browser', None)
        if browser is not None:
            browser.refresh()

    def _index_details(self):
        browser = getattr(self._active(), 'file_browser', None)
        if browser is not None:
            browser.show_index_details()

    def refresh(self, *args):
        from shiboken6 import isValid
        entries = list(self._entries())
        current = {browser for view, _floating, _dock in entries
                   if (browser := getattr(view, 'file_browser', None)) is not None
                   and getattr(browser, 'persistent_index', True)}
        for previous in tuple(self.connected - current):
            dock, destroyed = self._connections[previous]
            if isValid(previous):
                previous.index_progress.disconnect(self.refresh)
                previous.index_state_changed.disconnect(self.refresh)
                previous.destroyed.disconnect(destroyed)
            if dock is not None and isValid(dock):
                dock.topLevelChanged.disconnect(self.refresh)
            self._forget(previous)
        browsers = []
        for view, floating, dock in entries:
            browser = getattr(view,'file_browser',None)
            if browser is None or not getattr(browser, 'persistent_index', True): continue
            browsers.append((view,browser))
            presentation = (floating, browser.index_incomplete, browser.folder_busy,
                            getattr(browser, '_loading_cached_only', False), browser._index_paused, browser.network_location)
            if getattr(browser, '_workspace_presentation', None) != presentation:
                browser._workspace_presentation = presentation
                browser.workspace_status = not floating
                browser.index_status.setVisible(floating)
                browser.index_details_button.setVisible(floating and browser.index_incomplete)
                browser.index_activity.setVisible(floating and browser.folder_busy and not presentation[3] and not browser.network_location)
                browser._update_index_controls()
            if browser not in self.connected:
                self.connected.add(browser)
                browser.index_progress.connect(self.refresh)
                browser.index_state_changed.connect(self.refresh)
                if dock is not None:
                    dock.topLevelChanged.connect(self.refresh)
                destroyed = lambda obj=None, owner=browser: self._forget(owner)
                self._connections[browser] = dock, destroyed
                browser.destroyed.connect(destroyed)
        active = self._active()
        browser = getattr(active,'file_browser',None)
        if browser is not None and not getattr(browser, 'persistent_index', True):
            self.label.setText('Session-only folder · Persistent indexing and previews disabled')
            self.activity.hide()
            self.details_button.hide()
            self.refresh_button.setText('Refresh folder')
            self.refresh_button.setEnabled(not browser.operation.busy)
            return
        self.refresh_button.setText('Refresh index')
        running = len({item.folder_operation.root for _,item in browsers if item.folder_busy and not item.network_location
                       and not getattr(item, '_loading_cached_only', False)})
        message = browser.index_status.text() if browser else 'No folder open.'
        if running > 1: message += f' · {running} indexing locations'
        elif running and browser is not None and not browser.folder_busy:
            message += ' · Another tab is indexing'
        self.label.setText(message)
        self.label.setToolTip(message)
        self.activity.setVisible(bool(running))
        self.refresh_button.setVisible(browser is not None and not running)
        self.refresh_button.setEnabled(browser is not None and browser.calculate_folder_sizes and not browser.network_location)
        self.refresh_button.setToolTip(browser.refresh_button.toolTip() if browser else 'Refresh index')
        self.details_button.setVisible(browser is not None and browser.index_incomplete and not browser.network_location)


class ViewIndexStatus(WorkspaceIndexStatus):
    """Mirror one embedded browser view onto a host window's full-width status bar.

    Pages that show a single browser beside other panes call ``set_view`` when
    the shown view changes; ``None`` shows ``empty_message``.
    """
    def __init__(self, window, *, empty_message='No folder open.'):
        self._view = None
        self.empty_message = empty_message
        super().__init__(window, window=window)

    def _connect_host(self):
        pass

    def _entries(self):
        if self._view is not None and getattr(self._view, 'file_browser', None) is not None:
            yield self._view, False, None

    def _active(self):
        return self._view

    def set_view(self, view):
        self._view = view
        self.refresh()

    def refresh(self, *args):
        from shiboken6 import isValid
        if self._view is not None and not isValid(self._view):
            self._view = None
        WorkspaceIndexStatus.refresh(self)
        if getattr(self._view, 'file_browser', None) is None:
            self.label.setText(self.empty_message)
            for control in (self.activity, self.details_button, self.refresh_button):
                control.hide()
