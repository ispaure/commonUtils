"""Archive view items and aspect-preserving image display."""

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
from ...filesystem import format_size


def size_text(size):
    return '—' if size is None else format_size(size, binary_units=True)


class ImagePreview(qt.QLabel):
    def __init__(self):
        super().__init__()
        self.original = None
        self.setAlignment(qt.Qt.AlignmentFlag.AlignCenter)
        self.setSizePolicy(qt.QSizePolicy.Policy.Ignored, qt.QSizePolicy.Policy.Ignored)

    def set_preview(self, pixmap):
        self.original = pixmap
        self._scale()

    def _scale(self):
        if self.original is not None:
            self.setPixmap(self.original.scaled(self.size(), qt.Qt.AspectRatioMode.KeepAspectRatio,
                                               qt.Qt.TransformationMode.SmoothTransformation))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._scale()

    def clear(self):
        self.original = None
        super().clear()
