"""Slate scroll bars, overlaid when the operating system prefers it.

The style draws thin rounded scroll bars without arrow buttons. They are
painted here rather than by the stylesheet, because Qt turns off transient
(overlay) scroll bars for any stylesheet-styled QScrollBar.

macOS (System Settings > Appearance > Show scroll bars) and Windows 11
(Accessibility > Visual effects > Always show scrollbars) let people choose
overlay or permanent scroll bars. With overlay bars, scroll areas reserve no
space for them; a bar fades in while the pointer is over its view or the view
scrolls, and fades out shortly after. Other platforms keep permanent bars.
The preference is read again whenever the application is activated.
"""

import sys
from .. import pyside as qt

EXTENT = 10
SLIDER_MIN = 28
HIDE_DELAY_MS = 1000
FADE_MS = 160


def macos_overlay_preferred():
    """NSScroller.preferredScrollerStyle: 1 is overlay. It resolves Automatic by input device."""
    import ctypes
    import ctypes.util
    try:
        ctypes.cdll.LoadLibrary('/System/Library/Frameworks/AppKit.framework/AppKit')
        objc = ctypes.cdll.LoadLibrary(ctypes.util.find_library('objc'))
        objc.objc_getClass.restype = ctypes.c_void_p
        objc.objc_getClass.argtypes = [ctypes.c_char_p]
        objc.sel_registerName.restype = ctypes.c_void_p
        objc.sel_registerName.argtypes = [ctypes.c_char_p]
        send = ctypes.CFUNCTYPE(ctypes.c_long, ctypes.c_void_p, ctypes.c_void_p)(
            ctypes.cast(objc.objc_msgSend, ctypes.c_void_p).value)
        scroller = objc.objc_getClass(b'NSScroller')
        return bool(scroller) and send(scroller, objc.sel_registerName(b'preferredScrollerStyle')) == 1
    except (OSError, AttributeError, TypeError):
        return False


def windows_overlay_preferred():
    """Windows 11 hides scroll bars unless Always show scrollbars is on."""
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r'Control Panel\Accessibility') as key:
            return bool(winreg.QueryValueEx(key, 'DynamicScrollbars')[0])
    except OSError:
        return sys.getwindowsversion().build >= 22000


def overlay_preferred():
    if sys.platform == 'darwin':
        return macos_overlay_preferred()
    if sys.platform == 'win32':
        return windows_overlay_preferred()
    return False


def scroll_area(bar):
    widget = bar.parentWidget()
    while widget is not None and not isinstance(widget, qt.QAbstractScrollArea):
        widget = widget.parentWidget()
    return widget


class SlateStyle(qt.QProxyStyle):
    """Fusion with Slate scroll bars; `overlay` drives the transient hint."""

    def __init__(self, overlay=False):
        super().__init__(qt.QStyleFactory.create('Fusion'))
        # ThemeController keeps an existing style only when it is Fusion.
        self.setObjectName('fusion')
        self.overlay = overlay
        self.reveal = OverlayReveal(self)

    def styleHint(self, hint, option=None, widget=None, data=None):
        if hint == qt.QStyle.StyleHint.SH_ScrollBar_Transient:
            return int(self.overlay)
        return super().styleHint(hint, option, widget, data)

    def pixelMetric(self, metric, option=None, widget=None):
        if metric == qt.QStyle.PixelMetric.PM_ScrollBarExtent:
            return EXTENT
        if metric == qt.QStyle.PixelMetric.PM_ScrollBarSliderMin:
            return SLIDER_MIN
        if metric == qt.QStyle.PixelMetric.PM_ScrollView_ScrollBarOverlap:
            # Scroll areas give the viewport the bar's space only when they fully overlap.
            return EXTENT if self.overlay else 0
        return super().pixelMetric(metric, option, widget)

    def polish(self, target):
        if isinstance(target, qt.QScrollBar):
            # Defer: touching ancestors while a widget is still being constructed
            # would make PySide cache a base-class wrapper for it.
            qt.QTimer.singleShot(0, target, lambda bar=target: self.reveal.track(bar))
        elif isinstance(target, qt.QMenu):
            # The stylesheet rounds menu frames; without a transparent popup window
            # the square window background shows outside those corners on macOS.
            # Polish runs before the popup's native window is created.
            target.setAttribute(qt.Qt.WidgetAttribute.WA_TranslucentBackground)
        return super().polish(target)

    def subControlRect(self, control, option, sub, widget=None):
        if control != qt.QStyle.ComplexControl.CC_ScrollBar or not isinstance(option, qt.QStyleOptionSlider):
            return super().subControlRect(control, option, sub, widget)
        Sub = qt.QStyle.SubControl
        rect = option.rect
        horizontal = option.orientation == qt.Qt.Orientation.Horizontal
        length = rect.width() if horizontal else rect.height()
        if sub == Sub.SC_ScrollBarGroove:
            return qt.QRect(rect)
        if sub in (Sub.SC_ScrollBarAddLine, Sub.SC_ScrollBarSubLine, Sub.SC_ScrollBarFirst, Sub.SC_ScrollBarLast):
            return qt.QRect()
        span = option.maximum - option.minimum
        size = length if span <= 0 else max(SLIDER_MIN, length * option.pageStep // max(1, span + option.pageStep))
        size = min(size, length)
        start = qt.QStyle.sliderPositionFromValue(option.minimum, option.maximum, option.sliderPosition,
                                                  length - size, option.upsideDown)
        begin, end = {Sub.SC_ScrollBarSlider: (start, start + size), Sub.SC_ScrollBarSubPage: (0, start),
                      Sub.SC_ScrollBarAddPage: (start + size, length)}.get(sub, (0, 0))
        if begin == end and sub != Sub.SC_ScrollBarSlider:
            return qt.QRect()
        if horizontal:
            return qt.QRect(rect.x() + begin, rect.y(), end - begin, rect.height())
        return qt.QRect(rect.x(), rect.y() + begin, rect.width(), end - begin)

    def drawComplexControl(self, control, option, painter, widget=None):
        if control != qt.QStyle.ComplexControl.CC_ScrollBar or not isinstance(option, qt.QStyleOptionSlider):
            return super().drawComplexControl(control, option, painter, widget)
        opacity = self.reveal.opacity(widget) if self.overlay else 1.0
        if opacity <= 0 or option.maximum <= option.minimum:
            return None
        slider = self.subControlRect(control, option, qt.QStyle.SubControl.SC_ScrollBarSlider, widget)
        handle = qt.QRectF(slider).adjusted(2, 2, -2, -2)
        hovered = (option.state & qt.QStyle.StateFlag.State_MouseOver
                   and option.activeSubControls & qt.QStyle.SubControl.SC_ScrollBarSlider)
        pressed = option.state & qt.QStyle.StateFlag.State_Sunken
        role = (qt.QPalette.ColorRole.PlaceholderText if hovered or pressed else qt.QPalette.ColorRole.Mid)
        painter.save()
        painter.setRenderHint(qt.QPainter.RenderHint.Antialiasing)
        painter.setOpacity(painter.opacity() * opacity)
        painter.setPen(qt.Qt.PenStyle.NoPen)
        painter.setBrush(option.palette.color(role))
        radius = min(handle.width(), handle.height()) / 2
        painter.drawRoundedRect(handle, radius, radius)
        painter.restore()
        return None


class OverlayReveal(qt.QObject):
    """Fades overlay bars in on hover or scroll and out after a short delay."""

    def __init__(self, style):
        super().__init__()
        self.slate = style
        self.tracked = set()

    def opacity(self, bar):
        return getattr(bar, '_overlay_opacity', 0.0) if bar is not None else 1.0

    def track(self, bar):
        if getattr(bar, '_overlay_timer', None) is not None:
            return
        area = scroll_area(bar)
        timer = qt.QTimer(bar)
        timer.setSingleShot(True)
        timer.setInterval(HIDE_DELAY_MS)
        timer.timeout.connect(lambda bar=bar: self._settle(bar))
        fade = qt.QVariantAnimation(bar)
        fade.setDuration(FADE_MS)
        fade.valueChanged.connect(lambda value, bar=bar: self._paint(bar, value))
        bar._overlay_timer, bar._overlay_fade, bar._overlay_area = timer, fade, area
        bar._overlay_opacity = 0.0
        bar.valueChanged.connect(lambda *_, bar=bar: self.reveal(bar))
        bar.installEventFilter(self)
        if area is not None and getattr(area, '_overlay_filtered', None) is None:
            area._overlay_filtered = True
            area.installEventFilter(self)
        self.tracked.add(bar)
        bar.destroyed.connect(lambda *_, bar=bar: self.tracked.discard(bar))
        if self._hovered(bar):
            self.reveal(bar)

    @staticmethod
    def _paint(bar, value):
        bar._overlay_opacity = float(value)
        bar.update()

    def _hovered(self, bar):
        area = bar._overlay_area
        return bar.underMouse() or (area is not None and area.underMouse())

    def _fade(self, bar, target):
        fade = bar._overlay_fade
        if fade.state() == qt.QAbstractAnimation.State.Running and fade.endValue() == target:
            return
        if fade.state() != qt.QAbstractAnimation.State.Running and bar._overlay_opacity == target:
            return
        fade.stop()
        fade.setStartValue(bar._overlay_opacity)
        fade.setEndValue(float(target))
        fade.start()

    def reveal(self, bar):
        if not self.slate.overlay:
            return
        self._fade(bar, 1.0)
        bar._overlay_timer.start()

    def _settle(self, bar):
        if not self.slate.overlay:
            return
        if self._hovered(bar) or bar.isSliderDown():
            bar._overlay_timer.start()
        else:
            self._fade(bar, 0.0)

    def eventFilter(self, watched, event):
        kind = event.type()
        if kind not in (qt.QEvent.Type.Enter, qt.QEvent.Type.Leave):
            return False
        bars = ([watched] if isinstance(watched, qt.QScrollBar) else
                [bar for bar in (watched.verticalScrollBar(), watched.horizontalScrollBar())
                 if bar in self.tracked])
        for bar in bars:
            if kind == qt.QEvent.Type.Enter:
                self.reveal(bar)
            elif self.slate.overlay:
                bar._overlay_timer.start()
        return False

    def refresh(self):
        for bar in tuple(self.tracked):
            bar._overlay_fade.stop()
            bar._overlay_opacity = 1.0 if self.slate.overlay and self._hovered(bar) else 0.0
            bar.update()


class ScrollBarPreference(qt.QObject):
    """Installs the Slate style and follows the OS scroll bar preference."""

    def __init__(self, app):
        super().__init__(app)
        self.app = app
        self.style = SlateStyle(overlay_preferred())
        app.setStyle(self.style)
        app.applicationStateChanged.connect(self._state_changed)

    def _state_changed(self, state):
        if state == qt.Qt.ApplicationState.ApplicationActive:
            self.set_overlay(overlay_preferred())

    def set_overlay(self, overlay):
        if overlay == self.style.overlay:
            return
        self.style.overlay = overlay
        self.style.reveal.refresh()
        # Scroll areas read the transient hint when they lay out their bars.
        for widget in self.app.allWidgets():
            if isinstance(widget, qt.QAbstractScrollArea):
                qt.QApplication.sendEvent(widget, qt.QEvent(qt.QEvent.Type.StyleChange))


def install_scroll_bar_preference(app):
    preference = getattr(app, '_commonutils_scroll_bars', None)
    if preference is None:
        preference = ScrollBarPreference(app)
        app._commonutils_scroll_bars = preference
    return preference
