"""Dock header presentation, buttons and painting."""

# ----------------------------------------------------------------------------------------------------------------------
# AUTHORSHIP INFORMATION - THIS FILE BELONGS TO MARC-ANDRE VOYER HELPER FUNCTIONS CODEBASE

__author__ = 'Marc-André Voyer'
__copyright__ = 'Copyright (C) 2020-2026, Marc-André Voyer'
__license__ = "MIT License"
__maintainer__ = 'Marc-André Voyer'
__email__ = 'marcandre.voyer@gmail.com'
__status__ = 'Production'

# ----------------------------------------------------------------------------------------------------------------------

from .tab_commands import leaves_tab_strip
from .. import pyside as qt

from .tab_metrics import CONTROL_GAP, PRIMARY_CONTROL_SLOT, PRIMARY_TABS


class _WorkspaceTabStyle(qt.QProxyStyle):
    def pixelMetric(self, metric, option=None, widget=None):
        if metric == qt.QStyle.PixelMetric.PM_TabBar_ScrollButtonOverlap:
            return 0
        return super().pixelMetric(metric, option, widget)

    def styleHint(self, hint, option=None, widget=None, return_data=None):
        if hint == qt.QStyle.StyleHint.SH_TabBar_Alignment:
            # macOS centers native dock tabs, including our reserved + space.
            return qt.Qt.AlignmentFlag.AlignLeft.value
        return super().styleHint(hint, option, widget, return_data)


class _TabControlIcon:
    def __init__(self, control):
        self.control = control

    def paint(self, painter, rect, mode, state):
        painter.setRenderHint(qt.QPainter.RenderHint.Antialiasing)
        painter.translate(rect.x(), rect.y())
        painter.scale(rect.width() / 18, rect.height() / 18)
        group = (qt.QPalette.ColorGroup.Disabled if mode == qt.QIcon.Mode.Disabled
                 else qt.QPalette.ColorGroup.Active)
        palette = qt.QApplication.palette()
        pen = qt.QPen(palette.color(group, qt.QPalette.ColorRole.ButtonText), 1.5)
        pen.setCapStyle(qt.Qt.PenCapStyle.RoundCap)
        painter.setPen(pen)
        if self.control in ('close', 'dirty-close'):
            painter.drawLine(qt.QLineF(4, 4, 14, 14))
            painter.drawLine(qt.QLineF(14, 4, 4, 14))
            if self.control == 'dirty-close':
                painter.setPen(qt.Qt.PenStyle.NoPen)
                painter.setBrush(palette.brush(group, qt.QPalette.ColorRole.Highlight))
                painter.drawEllipse(qt.QPointF(2.8, 2.8), 2.2, 2.2)
        elif self.control == 'new':
            painter.drawLine(qt.QLineF(3.5, 9, 14.5, 9))
            painter.drawLine(qt.QLineF(9, 3.5, 9, 14.5))
        else:
            painter.drawPolyline([qt.QPointF(7, 4), qt.QPointF(2, 9), qt.QPointF(7, 14)])
            painter.drawLine(qt.QLineF(2, 9, 15, 9))


def _tab_button(control, tooltip, parent, callback=None, *, metrics=PRIMARY_TABS):
    from ..appearance.icons import set_painted_icon

    button = qt.QToolButton(parent)
    button.setToolTip(tooltip)
    button.setAccessibleName(tooltip)
    button.setAutoRaise(True)
    button.setFocusPolicy(qt.Qt.FocusPolicy.StrongFocus)
    button.setFixedSize(metrics.button, metrics.button)
    button.setToolButtonStyle(qt.Qt.ToolButtonStyle.ToolButtonIconOnly)
    button.setIconSize(qt.QSize(metrics.glyph, metrics.glyph))
    button.setStyleSheet(
        'QToolButton { padding: 0; border: 1px solid transparent; }'
        'QToolButton:hover { background: palette(midlight); }'
        'QToolButton:focus { border-color: palette(highlight); }'
    )
    set_painted_icon(button, _TabControlIcon, control, sizes=(metrics.glyph,))
    if callback is not None:
        button.clicked.connect(callback)
    return button


def set_tab_dirty(button, dirty):
    from ..appearance.icons import set_painted_icon

    if getattr(button, '_tab_dirty', False) == dirty:
        return
    button._tab_dirty = dirty
    button.setAccessibleName('Close tab (unsaved changes)' if dirty else 'Close tab')
    set_painted_icon(button, _TabControlIcon, 'dirty-close' if dirty else 'close',
                     sizes=(button.iconSize().width(),))


def set_tab_close_button(bar, index, button):
    # Qt centers the label within the space left by the tab's side widgets.
    # Reserve the close button's width on both sides without adding a control.
    spacer = qt.QWidget(bar)
    spacer.setFixedSize(button.width(), 1)
    spacer.setAttribute(qt.Qt.WidgetAttribute.WA_TransparentForMouseEvents)
    bar.setTabButton(index, qt.QTabBar.ButtonPosition.LeftSide, spacer)
    bar.setTabButton(index, qt.QTabBar.ButtonPosition.RightSide, button)


class _ElidingLabel(qt.QLabel):
    def _title_rect(self):
        bounds = self.contentsRect()
        center = self.parentWidget()._tab_rect().center().x() - self.x()
        half = min(center - bounds.left(), bounds.right() - center)
        if half >= 0 and self.fontMetrics().horizontalAdvance(self.text()) <= 2 * half + 1:
            return qt.QRect(center - half, bounds.y(), 2 * half + 1, bounds.height())
        return bounds

    def paintEvent(self, event):
        painter = qt.QStylePainter(self)
        try:
            bounds = self._title_rect()
            text = self.fontMetrics().elidedText(self.text(), qt.Qt.TextElideMode.ElideRight,
                                                 bounds.width())
            painter.drawItemText(bounds, self.alignment(), self.palette(),
                                 self.isEnabled(), text, qt.QPalette.ColorRole.WindowText)
        finally:
            painter.end()


class DockTabHeader(qt.QWidget):
    """Single-tab header with the same opaque dragging as grouped tab bars."""
    def __init__(self, dock):
        super().__init__(dock)
        layout = qt.QHBoxLayout(self)
        layout.setContentsMargins(PRIMARY_TABS.padding, 0, CONTROL_GAP, 0)
        layout.setSpacing(0)
        self.close_button = _tab_button('close', 'Close tab', self, dock.close)
        self.icon = qt.QLabel(self)
        self.icon.setAttribute(qt.Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        def update_icon(icon):
            self.icon.setPixmap(icon.pixmap(qt.QSize(PRIMARY_TABS.icon, PRIMARY_TABS.icon), self.devicePixelRatioF()))
            self.icon.setVisible(bool(dock.property('workspace_show_icon')) and not icon.isNull())
        update_icon(dock.windowIcon())
        dock.windowIconChanged.connect(update_icon)
        self.title = _ElidingLabel(dock.windowTitle(), self)
        self.title.setAlignment(qt.Qt.AlignmentFlag.AlignCenter)
        self.title.setMinimumWidth(0)
        self.title.setSizePolicy(qt.QSizePolicy.Policy.Ignored, qt.QSizePolicy.Policy.Preferred)
        self.title.setAttribute(qt.Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.new_button = _tab_button('new', 'New tab', self, lambda: dock.workspace.request_new_view())
        self.new_button.setVisible(dock.workspace.allow_new_tabs)
        layout.addWidget(self.icon)
        layout.addSpacing(CONTROL_GAP)
        layout.addWidget(self.title, 1)
        layout.addWidget(self.close_button)
        self.return_button = _tab_button('return', 'Dock to Main Window', self,
                                         lambda: dock.workspace.return_to_main(dock))
        self.return_button.hide()
        layout.addWidget(self.return_button)
        layout.addWidget(self.new_button)
        dock.windowTitleChanged.connect(self.title.setText)
        self.setFixedHeight(PRIMARY_TABS.height_for(self))
        self._press = None

    def sizeHint(self):
        # QDockWidget reserves its title area from this hint, even when the
        # title widget itself has been assigned a fixed height of zero.
        hint = super().sizeHint()
        hint.setHeight(self.minimumHeight())
        return hint

    def minimumSizeHint(self):
        hint = super().minimumSizeHint()
        hint.setHeight(self.minimumHeight())
        return hint

    def event(self, event):
        if event.type() == qt.QEvent.Type.ToolTip and self.parentWidget() is not None:
            from .workspace import tab_tooltip
            dock = self.parentWidget()
            detail = tab_tooltip(dock.widget()) if dock.widget() is not None else None
            title = dock.windowTitle()
            if title:
                qt.QToolTip.showText(event.globalPos(), f'{title}\n{detail}' if detail else title, self)
                return True
        return super().event(event)

    def mousePressEvent(self, event):
        if event.button() == qt.Qt.MouseButton.LeftButton:
            self._press = event.globalPosition().toPoint()
            event.accept()
        else:
            event.ignore()

    def mouseMoveEvent(self, event):
        if (self._press is not None and event.buttons() & qt.Qt.MouseButton.LeftButton
                and (event.globalPosition().toPoint() - self._press).manhattanLength() >= qt.QApplication.startDragDistance()
                and leaves_tab_strip(self, event.position().toPoint())):
            origin = self._press
            self._press = None
            self.parentWidget().workspace.begin_window_drag(self.parentWidget(), event.globalPosition().toPoint(), origin)
            event.accept()
        else:
            event.ignore()

    def mouseReleaseEvent(self, event):
        self._press = None
        if self.parentWidget().isFloating():
            event.ignore()
        else:
            event.accept()

    def mouseDoubleClickEvent(self, event):
        if event.button() == qt.Qt.MouseButton.LeftButton:
            dock = self.parentWidget()
            dock.workspace.toggle_detach(dock)
            event.accept()
        else:
            event.ignore()

    def _tab_rect(self):
        workspace = self.parentWidget().workspace
        reserve = PRIMARY_CONTROL_SLOT if workspace.allow_new_tabs else 0
        return qt.QStyle.visualRect(self.layoutDirection(), self.rect(), self.rect().adjusted(0, 0, -reserve, 0))

    def paintEvent(self, event):
        workspace = self.parentWidget().workspace
        rect = self._tab_rect()
        active = workspace.active_dock is self.parentWidget() and self.window().isActiveWindow()
        painter = qt.QStylePainter(self)
        try:
            painter.fillRect(rect, self.palette().brush(qt.QPalette.ColorRole.Base))
            indicator = qt.QPalette.ColorRole.Highlight if active else qt.QPalette.ColorRole.Mid
            painter.fillRect(rect.adjusted(0, rect.height() - PRIMARY_TABS.indicator, 0, 0),
                             self.palette().brush(indicator))
        finally:
            painter.end()
