"""Quiet known-harmless Qt warnings; every other Qt message passes through unchanged."""

# AUTHORSHIP INFORMATION

__author__ = "Marc-André Voyer"
__copyright__ = "Copyright (C) 2026, Marc-André Voyer"
__license__ = "MIT License"
__maintainer__ = "Marc-André Voyer"
__email__ = "marcandre.voyer@gmail.com"
__status__ = "Production"

import sys

from . import _api

# Font lists draw each family in its own font, so Qt measures every installed
# font. macOS ships legacy bitmap fonts (such as "GB18030 Bitmap") whose
# bearings Qt cannot compute; it warns once per font and draws them fine.
HARMLESS = (
    'Failed to compute left/right minimum bearings for',
)

_installed = None


def install_quiet_qt_messages():
    """Drop the HARMLESS warnings and web pages' console messages. Safe to call more than once."""
    global _installed
    if _installed is not None:
        return _installed
    previous = None

    def handler(kind, context, message):
        if kind == _api.QtMsgType.QtWarningMsg and message.startswith(HARMLESS):
            return
        if getattr(context, 'category', None) == 'js':
            # A web page's console (QtWebEngine's "js" category) can quote the page's own,
            # possibly private, content; pages that want their console override it themselves.
            return
        if previous is not None:
            previous(kind, context, message)
        else:
            sys.stderr.write(message + '\n')

    previous = _api.qInstallMessageHandler(handler)
    _installed = handler
    return handler
