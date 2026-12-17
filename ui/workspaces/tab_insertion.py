"""Insertion geometry and live spacing for horizontal tab drag targets."""

from .. import pyside as qt


def insertion_slot(bar, point):
    """Return a boundary in the original tab order, including its two ends."""
    rtl = bar.isRightToLeft()
    for index in range(bar.count()):
        center = bar.tabRect(index).center().x()
        before = point.x() > center if rtl else point.x() < center
        if before:
            return index
    return bar.count()


class TabInsertionPreview(qt.QWidget):
    """Slide snapshots of the real tabs while leaving the tab model untouched."""

    def __init__(self, bar):
        super().__init__(bar.parentWidget())
        self.bar = bar
        bar.destroyed.connect(self.deleteLater)
        self.setAttribute(qt.Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setAttribute(qt.Qt.WidgetAttribute.WA_NoSystemBackground)
        self.hide()
        self.animation = qt.QVariantAnimation(self)
        self.animation.setDuration(125)
        self.animation.setEasingCurve(qt.QEasingCurve.Type.OutCubic)
        self.animation.setStartValue(0.0)
        self.animation.setEndValue(1.0)
        self.animation.valueChanged.connect(lambda _: self.update())
        self.layout_key = None
        self.slot = None

    def show_slot(self, slot, moving=-1, width=0):
        bar = self.bar
        rects = [bar.tabRect(index) for index in range(bar.count())]
        key = (bar.size(), rects, moving, width)
        if key != self.layout_key or not self.isVisible():
            self.clear()
            # The strip stays scrollable in its original geometry. Leave its
            # scroller, if present, above the preview at the trailing edge.
            area = bar.rect()
            scrollers = [button for button in bar.findChildren(qt.QToolButton,
                         options=qt.Qt.FindChildOption.FindDirectChildrenOnly)
                         if button.isVisible() and button.objectName() in ('ScrollLeftButton', 'ScrollRightButton')]
            if scrollers:
                for button in scrollers:
                    if bar.isRightToLeft():
                        area.setLeft(max(area.left(), button.geometry().right() + 1))
                    else:
                        area.setRight(min(area.right(), button.geometry().left() - 1))
            elif isinstance(bar.parentWidget(), qt.QTabWidget):
                # Use the empty header beside a packed strip. Otherwise the
                # last shifted tab is clipped at the bar's original end.
                if bar.isRightToLeft():
                    area.setLeft(-bar.x())
                else:
                    area.setRight(bar.parentWidget().width() - bar.x() - 1)
            self.clip_origin = area.topLeft()
            self.setGeometry(qt.QRect(bar.mapTo(self.parentWidget(), self.clip_origin), area.size()))
            self.rects = rects
            self.tiles = [bar.grab(rect) for rect in rects]
            self.layout_key = key
            self.offsets = self.previous = [0] * len(rects)
        if slot != self.slot:
            direction = -1 if bar.isRightToLeft() else 1
            width = rects[moving].width() if 0 <= moving < len(rects) else min(max(36, width), 84)
            self.previous = self._interpolate()
            self.offsets = [direction * width * ((index >= slot) - (0 <= moving < index))
                            for index in range(len(rects))]
            self.moving = moving
            self.slot = slot
            self.gap_width = width
            self.animation.stop()
            self.animation.start()
        self.show()
        self.raise_()

    def _interpolate(self):
        fraction = self.animation.currentValue() if self.animation.state() == qt.QAbstractAnimation.State.Running else 1
        return [round(start + (end - start) * fraction) for start, end in zip(self.previous, self.offsets)]

    def clear(self):
        self.hide()
        self.animation.stop()
        self.slot = None

    def paintEvent(self, event):
        if self.slot is None:
            return
        offsets = self._interpolate()
        rtl = self.bar.isRightToLeft()
        if self.slot < len(self.rects):
            rect = self.rects[self.slot]
            left = (rect.right() + 1 if rtl else rect.left() - self.gap_width) + offsets[self.slot]
        elif self.rects:
            rect = self.rects[-1]
            left = (rect.left() - self.gap_width if rtl else rect.right() + 1) + offsets[-1]
            if self.moving == len(self.rects) - 1:
                left += self.gap_width if rtl else -self.gap_width
        else:
            left = self.bar.width() - self.gap_width if rtl else 0
        gap = qt.QRect(left, 1, self.gap_width, self.height() - 2)
        color = self.bar.palette().highlight().color()
        color.setAlpha(38)
        with qt.QPainter(self) as painter:
            painter.fillRect(self.rect(), self.bar.palette().window())
            painter.translate(-self.clip_origin.x(), -self.clip_origin.y())
            for index, (rect, tile) in enumerate(zip(self.rects, self.tiles)):
                if index != self.moving:
                    painter.drawPixmap(rect.topLeft() + qt.QPoint(offsets[index], 0), tile)
            if gap.isValid():
                if 0 <= self.moving < len(self.tiles):
                    painter.setOpacity(.65)
                    painter.drawPixmap(qt.QPoint(gap.left(), self.rects[self.moving].top()), self.tiles[self.moving])
                    painter.setOpacity(1)
                painter.fillRect(gap, color)
                painter.fillRect(gap.left(), gap.top(), 2, gap.height(), self.bar.palette().highlight())
