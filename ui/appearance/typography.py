"""Portable font settings, expressed as points at a 96-logical-DPI reference."""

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


def font_dpi():
    """Return Qt's font resolution without touching GUI APIs before startup."""
    app = qt.QGuiApplication.instance()
    if not isinstance(app, qt.QGuiApplication):
        return 96.0
    # While a display is being removed (a headless VM detaching its virtual
    # screen), Qt can briefly hand out a freed screen address whose Python
    # wrapper now belongs to another object; use any real screen instead.
    for screen in (app.primaryScreen(), *app.screens()):
        if isinstance(screen, qt.QScreen):
            return screen.logicalDotsPerInchY()
    return 96.0


def point_size(size):
    """Convert a saved reference size to Qt points; keep OS display scaling."""
    return float(size) * 96.0 / font_dpi()


def setting_size(font):
    """Convert a rendered QFont back to the reference size used by zoom/settings."""
    if font.pixelSize() > 0:
        return font.pixelSize() * 72.0 / 96.0
    return font.pointSizeF() * font_dpi() / 96.0
