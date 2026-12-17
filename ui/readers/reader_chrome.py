"""Shared reader presentation: scalable icons, controls and window-state handling.

No format/loading/navigation policy lives here. Hosts retain their public widget
handles and supply actions; both text and image readers use the same geometry.
"""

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
from ..appearance.icons import painted_icon, set_painted_icon

from .layout import READER_LAYOUT

READER_MARGINS = READER_LAYOUT.desktop_margins
READER_SPACING = READER_LAYOUT.spacing


class ReaderIcon(qt.QIconEngine):
    """Palette-aware line icons with identical appearance across platforms."""
    def __init__(self, name):
        super().__init__()
        self.name = name

    def clone(self):
        return ReaderIcon(self.name)

    def paint(self, painter, rect, mode, state):
        painter.save()
        painter.setRenderHint(qt.QPainter.RenderHint.Antialiasing)
        painter.translate(rect.x(), rect.y())
        painter.scale(rect.width() / 24, rect.height() / 24)
        palette = qt.QApplication.palette()
        group = qt.QPalette.ColorGroup.Disabled if mode == qt.QIcon.Mode.Disabled else qt.QPalette.ColorGroup.Active
        role = (qt.QPalette.ColorRole.Highlight if state == qt.QIcon.State.On and mode != qt.QIcon.Mode.Disabled
                else qt.QPalette.ColorRole.ButtonText)
        pen = qt.QPen(palette.color(group, role), 1.7)
        pen.setCapStyle(qt.Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(qt.Qt.PenJoinStyle.RoundJoin)
        painter.setPen(pen)
        painter.setBrush(qt.Qt.BrushStyle.NoBrush)
        if self.name == 'fullscreen':
            for x, y, sx, sy in ((4, 4, 1, 1), (20, 4, -1, 1), (4, 20, 1, -1), (20, 20, -1, -1)):
                if state == qt.QIcon.State.On:
                    x, y, sx, sy = x + sx * 5, y + sy * 5, -sx, -sy
                painter.drawLine(qt.QLineF(x, y, x + sx * 5, y))
                painter.drawLine(qt.QLineF(x, y, x, y + sy * 5))
        elif self.name == 'close':
            painter.drawLine(qt.QLineF(6, 6, 18, 18))
            painter.drawLine(qt.QLineF(18, 6, 6, 18))
        elif self.name == 'search':
            painter.drawEllipse(qt.QRectF(4, 4, 11, 11))
            painter.drawLine(qt.QLineF(14, 14, 20, 20))
        elif self.name == 'book-chapters':
            book = qt.QPainterPath(qt.QPointF(12, 6))
            book.cubicTo(9.5, 4, 6, 3.5, 3, 4.5)
            book.lineTo(3, 18)
            book.cubicTo(6, 17, 9.5, 17.5, 12, 19.5)
            book.cubicTo(14.5, 17.5, 18, 17, 21, 18)
            book.lineTo(21, 4.5)
            book.cubicTo(18, 3.5, 14.5, 4, 12, 6)
            book.closeSubpath()
            painter.drawPath(book)
            painter.drawLine(qt.QLineF(12, 6, 12, 19.5))
            for y in (8, 12):
                painter.drawLine(qt.QLineF(6, y, 9, y + .5))
                painter.drawLine(qt.QLineF(15, y + .5, 18, y))
        elif self.name == 'up':
            painter.drawPolyline([qt.QPointF(5, 15), qt.QPointF(12, 9), qt.QPointF(19, 15)])
        elif self.name in ('previous', 'next', 'previous-file', 'next-file'):
            forward = self.name.startswith('next')
            x, dx = (15, -6) if forward else (9, 6)
            painter.drawPolyline([qt.QPointF(x + dx, 5), qt.QPointF(x, 12), qt.QPointF(x + dx, 19)])
            if self.name.endswith('file'):
                stop = 19 if forward else 5
                painter.drawLine(qt.QLineF(stop, 5, stop, 19))
        elif self.name == 'sidebar':
            painter.drawRoundedRect(qt.QRectF(3, 4, 18, 16), 1.5, 1.5)
            painter.drawLine(qt.QLineF(9, 4, 9, 20))
            for y in (8, 12, 16):
                painter.drawLine(qt.QLineF(5, y, 7, y))
        elif self.name == 'appearance':
            font = qt.QFont(painter.font())
            font.setPixelSize(17)
            font.setBold(True)
            painter.setFont(font)
            painter.drawText(qt.QRectF(1, 0, 22, 24), qt.Qt.AlignmentFlag.AlignCenter, 'Aa')
        elif self.name == 'layout':
            painter.drawRoundedRect(qt.QRectF(3, 4, 18, 16), 1.5, 1.5)
            painter.drawLine(qt.QLineF(12, 4, 12, 20))
        elif self.name in ('back15', 'forward15'):
            painter.drawArc(qt.QRectF(3, 3, 18, 18), 50 * 16, 280 * 16)
            if self.name == 'back15':
                painter.drawPolyline([qt.QPointF(8, 2), qt.QPointF(3, 5), qt.QPointF(7, 8)])
            else:
                painter.drawPolyline([qt.QPointF(16, 2), qt.QPointF(21, 5), qt.QPointF(17, 8)])
            font = qt.QFont(painter.font()); font.setPixelSize(10); painter.setFont(font)
            painter.drawText(qt.QRectF(3, 4, 18, 17), qt.Qt.AlignmentFlag.AlignCenter, '15')
        elif self.name == 'reset':
            painter.drawArc(qt.QRectF(3, 3, 18, 18), 50 * 16, 280 * 16)
            painter.drawPolyline([qt.QPointF(8, 2), qt.QPointF(3, 5), qt.QPointF(7, 8)])
        elif self.name == 'play':
            painter.drawPolygon([qt.QPointF(7, 4), qt.QPointF(20, 12), qt.QPointF(7, 20)])
        elif self.name == 'pause':
            painter.drawRoundedRect(qt.QRectF(6, 4, 4, 16), 1, 1)
            painter.drawRoundedRect(qt.QRectF(14, 4, 4, 16), 1, 1)
        elif self.name == 'speaker':
            painter.drawPolygon([qt.QPointF(3, 9), qt.QPointF(7, 9), qt.QPointF(12, 5),
                                 qt.QPointF(12, 19), qt.QPointF(7, 15), qt.QPointF(3, 15)])
            painter.drawArc(qt.QRectF(10, 7, 8, 10), -65 * 16, 130 * 16)
            painter.drawArc(qt.QRectF(9, 3, 14, 18), -60 * 16, 120 * 16)
        elif self.name == 'stop':
            painter.drawRoundedRect(qt.QRectF(5, 5, 14, 14), 1, 1)
        elif self.name == 'edit':
            painter.drawPolygon([qt.QPointF(4, 16), qt.QPointF(16, 4), qt.QPointF(20, 8),
                                 qt.QPointF(8, 20), qt.QPointF(3, 21)])
            painter.drawLine(qt.QLineF(13, 7, 17, 11))
        elif self.name == 'save':
            # The same floppy outline as the canvas and notebook toolbars.
            painter.drawPolygon([qt.QPointF(3, 3), qt.QPointF(17, 3), qt.QPointF(21, 7),
                                 qt.QPointF(21, 21), qt.QPointF(3, 21)])
            painter.drawPolyline([qt.QPointF(7, 3), qt.QPointF(7, 10), qt.QPointF(17, 10), qt.QPointF(17, 3)])
            painter.drawPolyline([qt.QPointF(7, 21), qt.QPointF(7, 14), qt.QPointF(17, 14), qt.QPointF(17, 21)])
        elif self.name == 'read':
            painter.drawRoundedRect(qt.QRectF(5, 3, 14, 18), 1, 1)
            for y in (8, 12, 16):
                painter.drawLine(qt.QLineF(8, y, 16, y))
        elif self.name == 'close':
            painter.drawLine(qt.QLineF(6, 6, 18, 18))
            painter.drawLine(qt.QLineF(18, 6, 6, 18))
        painter.restore()

    def pixmap(self, size, mode, state):
        pixmap = qt.QPixmap(size)
        pixmap.fill(qt.Qt.GlobalColor.transparent)
        painter = qt.QPainter(pixmap)
        self.paint(painter, pixmap.rect(), mode, state)
        painter.end()
        return pixmap


def reader_icon(name):
    return painted_icon(ReaderIcon, name)


def plain_menu_button(button):
    """Draw a row's menu button as a plain glyph: no frame and no drop-down arrow.

    Row commands show only hover and pressed states, like ``reader_button``.
    """
    button.setAutoRaise(True)
    button.setStyleSheet('QToolButton::menu-indicator { image: none; width: 0; }')
    return button


def plain_picker(combo):
    """Draw a row's mode picker as plain text and its chevron, without a field frame."""
    combo.setFrame(False)
    combo.setSizeAdjustPolicy(qt.QComboBox.SizeAdjustPolicy.AdjustToContents)
    combo.setStyleSheet('QComboBox { border: 0; border-radius: 4px; background: transparent; padding: 2px 6px; }'
                        ' QComboBox:hover { background: palette(midlight); }')
    return combo


def install_document_tool_palette(app, light, dark):
    """Let a host share its document window colors with native tool rows."""
    app._document_tool_palette = qt.QColor(light), qt.QColor(dark)


class _DocumentToolSurface(qt.QWidget):
    def __init__(self):
        super().__init__()
        self.setBackgroundRole(qt.QPalette.ColorRole.Window)
        self.setAutoFillBackground(True)
        self._update_background()

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() in (qt.QEvent.Type.ApplicationPaletteChange, qt.QEvent.Type.StyleChange):
            self._update_background()

    def _update_background(self):
        app = qt.QApplication.instance()
        if colors := getattr(app, '_document_tool_palette', None):
            role = qt.QPalette.ColorRole.Window
            palette = self.palette()
            dark = app.palette().color(role).lightness() < 128
            palette.setColor(role, colors[dark])
            self.setPalette(palette)


def document_tool_row(parent_layout, *, index=None):
    """Add a centered tool row to a document column and return its layout."""
    surface = _DocumentToolSurface()
    row = qt.QHBoxLayout(surface)
    row.setContentsMargins(0, 0, 0, 0)
    row.setSpacing(READER_SPACING)
    row.setAlignment(qt.Qt.AlignmentFlag.AlignHCenter)
    if index is None:
        parent_layout.addWidget(surface)
    else:
        parent_layout.insertWidget(index, surface)
    return row


def reader_button(parent, name, *, action=None, icon=None, text=None):
    """Consistent 32-pixel controls; clicks leave reading-pane keyboard focus alone."""
    button = qt.QToolButton(parent)
    if action is not None:
        if icon:
            set_painted_icon(action, ReaderIcon, icon)
        button.setDefaultAction(action)
    elif icon:
        set_painted_icon(button, ReaderIcon, icon)
    extent = READER_LAYOUT.document_icon_extent
    button.setIconSize(qt.QSize(extent, extent))
    button.setAutoRaise(True)
    button.setFocusPolicy(qt.Qt.FocusPolicy.TabFocus)
    button.setMinimumHeight(32)
    button.setMinimumWidth(32)
    button.setToolButtonStyle(qt.Qt.ToolButtonStyle.ToolButtonIconOnly if icon else qt.Qt.ToolButtonStyle.ToolButtonTextOnly)
    if text:
        button.setText(text)
    def sync():
        label = action.text().replace('&', '') if action is not None and icon == 'fullscreen' else name
        shortcut = action.shortcut().toString(qt.QKeySequence.SequenceFormat.NativeText) if action is not None else ''
        button.setAccessibleName(label)
        button.setToolTip(f'{label} ({shortcut})' if shortcut else label)
    sync()
    if action is not None:
        action.changed.connect(sync)
    return button


class ReaderLabel(qt.QLabel):
    """Single-line title/status with full text in its tooltip and accessible value."""
    def __init__(self, text='', parent=None, *, muted=False):
        super().__init__(text, parent)
        self.setTextFormat(qt.Qt.TextFormat.PlainText)
        self.setSizePolicy(qt.QSizePolicy.Policy.Ignored, qt.QSizePolicy.Policy.Preferred)
        self.setMinimumWidth(0)
        self.setMinimumHeight(24)
        if muted:
            self.setForegroundRole(qt.QPalette.ColorRole.PlaceholderText)
        self.setToolTip(text)

    def setText(self, text):
        super().setText(text)
        self.setToolTip(text)

    def minimumSizeHint(self):
        hint = super().minimumSizeHint()
        hint.setWidth(0)
        return hint

    def paintEvent(self, event):
        painter = qt.QPainter(self)
        color = self.palette().color(self.foregroundRole())
        painter.setPen(color)
        text = self.fontMetrics().elidedText(self.text(), qt.Qt.TextElideMode.ElideMiddle, self.contentsRect().width())
        painter.drawText(self.contentsRect(), self.alignment(), text)


class ReaderFullscreen(qt.QObject):
    """Keep action/icon state aligned with native full screen; restore maximization."""
    def __init__(self, owner, action):
        super().__init__(owner)
        self.owner = owner
        self.action = action
        self._window = None
        self._maximized = False
        set_painted_icon(action, ReaderIcon, 'fullscreen')
        self.sync()

    def window(self):
        window = self.owner.window()
        if window is not self._window:
            if self._window is not None:
                self._window.removeEventFilter(self)
            self._window = window
            window.installEventFilter(self)
        return window

    def sync(self):
        active = self.window().isFullScreen()
        self.action.setChecked(active)
        self.action.setText('Exit full screen' if active else 'Full screen')

    def toggle(self):
        window = self.window()
        if window.isFullScreen():
            self.leave()
        else:
            self._maximized = window.isMaximized()
            window.showFullScreen()
            self.sync()

    def leave(self):
        window = self.window()
        if window.isFullScreen():
            window.showMaximized() if self._maximized else window.showNormal()
        self.sync()

    def eventFilter(self, watched, event):
        if event.type() == qt.QEvent.Type.WindowStateChange:
            if self.window().isFullScreen() and not event.oldState() & qt.Qt.WindowState.WindowFullScreen:
                self._maximized = bool(event.oldState() & qt.Qt.WindowState.WindowMaximized)
            self.sync()
        return False


def reading_spin(parent, *, minimum, maximum, value, label, suffix='', step=1, changed=None):
    """Consistent reader appearance control; range and change policy are supplied."""
    spin = qt.QSpinBox(parent)
    spin.setRange(minimum, maximum)
    spin.setSingleStep(step)
    spin.setValue(value)
    spin.setSuffix(suffix)
    spin.setAccessibleName(label)
    spin.setMinimumHeight(32)
    spin.setKeyboardTracking(False)
    if changed is not None:
        spin.valueChanged.connect(changed)
    return spin


class _PopupReplayGuard(qt.QObject):
    def eventFilter(self, popup, event):
        if event.type() == qt.QEvent.Type.MouseButtonPress:
            # Qt clears this attribute on each new press. Restore it before
            # the popup's default outside-press handler dismisses the window.
            popup.setAttribute(qt.Qt.WidgetAttribute.WA_NoMouseReplay, True)
        return False


def prevent_reader_popup_replay(popup):
    """Keep dismissal clicks from being replayed onto a reader toolbar."""
    if not hasattr(popup, '_reader_replay_guard'):
        popup._reader_replay_guard = _PopupReplayGuard(popup)
        popup.installEventFilter(popup._reader_replay_guard)
    popup.setAttribute(qt.Qt.WidgetAttribute.WA_NoMouseReplay, True)


def show_reader_popup(popup, anchor, *, align_right=False):
    """Place a popup below its control, clamped to that control's screen."""
    point = anchor.mapToGlobal(qt.QPoint(anchor.width() if align_right else 0, anchor.height()))
    screen = anchor.screen().availableGeometry()
    x = point.x() - popup.width() if align_right else point.x()
    popup.move(max(screen.left(), min(x, screen.right() - popup.width() + 1)),
               max(screen.top(), min(point.y(), screen.bottom() - popup.height() + 1)))
    prevent_reader_popup_replay(popup)
    popup.show()
