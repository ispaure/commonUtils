"""Shared compact status footers, matching the File Browser presentation."""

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
from .styling import styling
from weakref import ref
from shiboken6 import isValid


class StatusLine(qt.QLabel):
    def __init__(self, text='', parent=None):
        super().__init__(parent)
        self.full_text = str(text)
        self._styling_status = False
        self.setTextFormat(qt.Qt.TextFormat.PlainText)
        self.setMinimumWidth(0)
        self.setSizePolicy(qt.QSizePolicy.Policy.Ignored, qt.QSizePolicy.Policy.Fixed)
        self.setContentsMargins(10, 6, 10, 6)
        styling().bind(self, 'ui', self._appearance)
        self.setText(text)

    def _appearance(self):
        if self._styling_status:
            return
        self._styling_status = True
        color = self.palette().color(qt.QPalette.ColorRole.PlaceholderText).name()
        self.setForegroundRole(qt.QPalette.ColorRole.PlaceholderText)
        font = styling().font('ui')
        font.setItalic(True)
        self.setFont(font)
        self.setStyleSheet(f'QLabel {{ color: {color}; font-size: {font.pointSizeF()}pt; font-style: italic; }}')
        self._fit()
        self._styling_status = False

    def setWordWrap(self, enabled):
        super().setWordWrap(False)

    def setText(self, text):
        self.full_text = str(text)
        self.setToolTip(self.full_text)
        self.setAccessibleDescription(self.full_text)
        self._fit()

    def clear(self):
        self.setText('')

    def text(self):
        return self.full_text

    def _fit(self):
        super().setText(self.fontMetrics().elidedText(self.full_text.replace('\n', ' · '),
            qt.Qt.TextElideMode.ElideMiddle, max(0, self.contentsRect().width())))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._fit()

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() == qt.QEvent.Type.PaletteChange:
            self._appearance()
        else:
            self._fit()

    def sizeHint(self):
        margins = self.contentsMargins()
        return qt.QSize(0, self.fontMetrics().height() + margins.top() + margins.bottom() + 4)

    def minimumSizeHint(self):
        return self.sizeHint()


class StatusFooter(qt.QWidget):
    """One-line panel footer with an elided message and optional trailing controls.

    Append controls with ``layout().addWidget(control)``. The footer keeps its
    natural row height while the panel's main content takes the remaining space.
    """
    def __init__(self, text='', parent=None):
        super().__init__(parent)
        self.setSizePolicy(qt.QSizePolicy.Policy.Expanding, qt.QSizePolicy.Policy.Fixed)
        row = qt.QHBoxLayout(self)
        row.setContentsMargins(0, 0, 10, 0)
        row.setSpacing(6)
        self.message = StatusLine(text, self)
        row.addWidget(self.message, 1)

    def add_activity(self):
        """Append the standard footer progress bar, hidden and indeterminate until shown."""
        bar = qt.QProgressBar()
        bar.setMaximumWidth(FOOTER_ACTIVITY_WIDTH)
        bar.setSizePolicy(qt.QSizePolicy.Policy.Preferred, qt.QSizePolicy.Policy.Fixed)
        bar.setRange(0, 0)
        bar.hide()
        self.layout().addWidget(bar)
        return bar


# Panel footers (StatusFooter, OperationProgress) share one progress-bar width.
FOOTER_ACTIVITY_WIDTH = 140

# One window footer for every view: the same row height, message font,
# compact trailing controls and an activity bar inset from the window corner.
STATUS_ACTIVITY_SIZE = (100, 8)
STATUS_EDGE_INSET = 14
STATUS_SPACING = 6


class StatusBarRow(qt.QWidget):
    """The shared one-line window status bar.

    Hosts put it in a full-width ``QStatusBar`` with :func:`install_status_row`.
    ``message`` is a :class:`StatusLine`; append buttons with ``add_control`` and
    a busy indicator with ``add_activity``. The activity bar stays last, keeps a
    fixed size, is centred vertically and stays clear of rounded window corners.
    """
    def __init__(self, parent=None, *, message=None):
        super().__init__(parent)
        self.setSizePolicy(qt.QSizePolicy.Policy.Expanding, qt.QSizePolicy.Policy.Fixed)
        row = qt.QHBoxLayout(self)
        row.setContentsMargins(0, 0, STATUS_EDGE_INSET, 0)
        row.setSpacing(STATUS_SPACING)
        self.message = message if message is not None else StatusLine(parent=self)
        self.message.setContentsMargins(0, 0, 0, 0)
        row.addWidget(self.message, 1)
        self.activity = None

    def compact_font(self):
        from .typography import point_size, setting_size
        font = qt.QFont(self.message.font())
        font.setItalic(False)
        font.setPointSizeF(point_size(max(7.0, setting_size(font) - .75)))
        return font

    def add_control(self, widget):
        """Add a compact trailing control before the activity bar."""
        widget.setFont(self.compact_font())
        if isinstance(widget, qt.QPushButton):
            widget.setStyleSheet('QPushButton { min-height: 0px; padding: 2px 6px; }')
        index = self.layout().indexOf(self.activity) if self.activity is not None else -1
        self.layout().insertWidget(index if index >= 0 else self.layout().count(), widget)
        return widget

    def add_widget(self, widget, stretch=0):
        """Add another footer (such as an operation's progress) before the controls."""
        self.layout().insertWidget(1, widget, stretch)
        return widget

    def add_activity(self, bar):
        bar.setFixedSize(*STATUS_ACTIVITY_SIZE)
        bar.setTextVisible(False)
        bar.setStyleSheet('QProgressBar { min-height: 0px; }')
        self.layout().addWidget(bar, 0, qt.Qt.AlignmentFlag.AlignVCenter)
        self.activity = bar
        return bar


def install_status_row(window, row=None):
    """Mount the shared row across ``window``'s full-width status bar."""
    bar = window.statusBar()
    bar.setSizeGripEnabled(False)
    # A single hairline separates the footer from the panes above it.
    bar.setStyleSheet('QStatusBar { border-top: 1px solid palette(mid); } QStatusBar::item { border: none; }')
    row = row if row is not None else StatusBarRow()
    bar.addWidget(row, 1)
    return row


def compact_operation_footer(footer, row):
    """Fit an OperationProgress-style footer into a shared status row."""
    layout = footer.layout()
    layout.setDirection(qt.QBoxLayout.Direction.LeftToRight)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(STATUS_SPACING)
    footer.message.setContentsMargins(0, 0, 0, 0)
    footer.bar.setFixedSize(*STATUS_ACTIVITY_SIZE)
    footer.bar.setTextVisible(False)
    footer.bar.setStyleSheet('QProgressBar { min-height: 0px; }')
    footer.cancel_button.setFont(row.compact_font())
    footer.cancel_button.setStyleSheet('QPushButton { min-height: 0px; padding: 2px 6px; }')
    return footer


def style_status_bar(bar):
    """Apply the same font/color to native QStatusBar messages without moving controls."""
    bar.setSizeGripEnabled(False)
    weak = ref(bar)
    def apply():
        bar = weak()
        if bar is None or not isValid(bar):
            return
        color = bar.palette().color(qt.QPalette.ColorRole.PlaceholderText).name()
        font = styling().font('ui')
        font.setItalic(True)
        bar.setFont(font)
        bar.setStyleSheet(f'QStatusBar {{ color: {color}; font-size: {font.pointSizeF()}pt; font-style: italic; }} QStatusBar::item {{ border: none; }}')
    styling().bind(bar, 'ui', apply)
