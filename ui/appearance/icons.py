"""Native Qt icons rendered from Python painters, without Python engine ownership."""

# ----------------------------------------------------------------------------------------------------------------------
# AUTHORSHIP INFORMATION - THIS FILE BELONGS TO MARC-ANDRE VOYER HELPER FUNCTIONS CODEBASE

__author__ = 'Marc-André Voyer'
__copyright__ = 'Copyright (C) 2020-2026, Marc-André Voyer'
__license__ = "MIT License"
__maintainer__ = 'Marc-André Voyer'
__email__ = 'marcandre.voyer@gmail.com'
__status__ = 'Production'

# ----------------------------------------------------------------------------------------------------------------------

from functools import lru_cache
from .. import pyside as qt

# Logical sizes rendered by default; a painter used at another size passes its own.
ICON_SIZES = (16, 24, 32)


@lru_cache(maxsize=128)
def _render(painter_type, key, palette_key, sizes=ICON_SIZES):
    painter_source = painter_type(key)
    icon = qt.QIcon()
    for size in sizes:
        for ratio in (1, 2):
            for mode in (qt.QIcon.Mode.Normal, qt.QIcon.Mode.Disabled, qt.QIcon.Mode.Active, qt.QIcon.Mode.Selected):
                for state in (qt.QIcon.State.Off, qt.QIcon.State.On):
                    pixmap = qt.QPixmap(size * ratio, size * ratio)
                    pixmap.setDevicePixelRatio(ratio)
                    pixmap.fill(qt.Qt.GlobalColor.transparent)
                    painter = qt.QPainter(pixmap)
                    try:
                        painter_source.paint(painter, qt.QRect(0, 0, size, size), mode, state)
                    finally:
                        painter.end()
                    icon.addPixmap(pixmap, mode, state)
    return icon


def painted_icon(painter_type, key, *, sizes=ICON_SIZES):
    """Render ``painter_type(key)`` at ``sizes`` (logical pixels, 1x and 2x) for the current palette.

    ``key`` must be hashable; painters that take extra options (a badge count,
    a fixed colour name) receive them as a tuple key.
    """
    # QIcon owns only its native pixmap engine, never a Python QIconEngine wrapper.
    return qt.QIcon(_render(painter_type, key, qt.QApplication.palette().cacheKey(), tuple(sizes)))


class _IconBinding(qt.QObject):
    def __init__(self, target, painter_type, key, sizes=ICON_SIZES):
        super().__init__(target)
        self.target = target
        self.painter_type, self.key, self.sizes = painter_type, key, sizes
        qt.QApplication.instance().paletteChanged.connect(self.refresh)
        self.refresh()

    def refresh(self, *args):
        self.target.setIcon(painted_icon(self.painter_type, self.key, sizes=self.sizes))


def set_painted_icon(target, painter_type, key, *, sizes=ICON_SIZES):
    """Set a native icon and refresh its palette when the application's theme changes."""
    binding = getattr(target, '_painted_icon_binding', None)
    if binding is None:
        target._painted_icon_binding = _IconBinding(target, painter_type, key, tuple(sizes))
    else:
        binding.painter_type, binding.key, binding.sizes = painter_type, key, tuple(sizes)
        binding.refresh()
