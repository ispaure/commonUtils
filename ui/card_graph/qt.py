"""Qt card chrome, input signals and connection painting."""

from PySide6.QtCore import QEvent, QPointF, Qt, Signal
from PySide6.QtGui import QPen, QPolygonF
from PySide6.QtWidgets import QPushButton, QToolTip

from .geometry import CARD_RADIUS, arrowhead


class CardButton(QPushButton):
    """Focusable card surface with caller-owned content and activation."""

    focused = Signal()
    hovered = Signal(bool)
    keyboard_trace = Signal(bool)

    def __init__(self, parent=None, *, suppress_tooltips=False):
        super().__init__(parent)
        self.setObjectName('linkedCard')
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.suppress_tooltips = suppress_tooltips

    def event(self, event):
        if event.type() == QEvent.Type.ToolTip and self.suppress_tooltips:
            QToolTip.hideText()
            return True
        return super().event(event)

    def enterEvent(self, event):
        super().enterEvent(event)
        self.hovered.emit(True)

    def leaveEvent(self, event):
        super().leaveEvent(event)
        self.hovered.emit(False)

    def focusInEvent(self, event):
        super().focusInEvent(event)
        self.focused.emit()
        if event.reason() in (Qt.FocusReason.TabFocusReason, Qt.FocusReason.BacktabFocusReason,
                              Qt.FocusReason.ShortcutFocusReason):
            self.keyboard_trace.emit(True)

    def focusOutEvent(self, event):
        super().focusOutEvent(event)
        self.keyboard_trace.emit(False)

    def sizeHint(self):
        hint = super().sizeHint()
        if self.layout() is not None:
            hint.setHeight(max(hint.height(), self.layout().totalHeightForWidth(self.width())))
        return hint

    def minimumSizeHint(self):
        return self.sizeHint()

    def set_chrome(self, *, background, foreground, border, radius=CARD_RADIUS, additional_style=''):
        """Apply the host palette without styling the card's nested buttons."""
        selector = f'QPushButton#{self.objectName()}'
        stylesheet = f'''
            {selector} {{ background: {background}; color: {foreground};
                border: 2px solid {border}; border-radius: {radius}px; text-align: left; }}
            {selector}:hover, {selector}:checked {{ border: 2px solid palette(highlight); }}
            {selector}:focus {{ border: 2px dashed palette(highlight); }}
            {selector} QLabel {{ color: {foreground}; background: transparent; }}
        ''' + additional_style
        if self.styleSheet() != stylesheet:
            self.setStyleSheet(stylesheet)


def arrow_polygon(start, tip, length=8, half_width=4):
    """Adapt the shared arrowhead to a painter polygon."""
    points = arrowhead((start.x(), start.y()), (tip.x(), tip.y()), length, half_width)
    return QPolygonF([QPointF(x, y) for x, y in points])


def paint_connection(painter, pen, path, arrows=(), junctions=(), *, junction_radius=2.5):
    """Paint a host-routed path with optional arrowheads and branch marks."""
    painter.save()
    try:
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(path)
        painter.setPen(QPen(pen.color(), 1))
        painter.setBrush(pen.color())
        for arrow in arrows:
            painter.drawPolygon(arrow)
        for point in junctions:
            painter.drawEllipse(point, junction_radius, junction_radius)
    finally:
        painter.restore()
