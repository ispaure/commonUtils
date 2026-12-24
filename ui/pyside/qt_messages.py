"""Quiet known-harmless Qt warnings and web consoles; scrub every other Qt message."""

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
        # Qt's own handler writes to the native log, past Python's scrubbed streams. Its
        # messages can quote a file path or a document's text, so they are scrubbed, and a
        # protected process keeps only their category.
        # Only a host that installed the diagnostics privacy guard has it loaded; importing it
        # here would change what the host's own startup imports.
        privacy = sys.modules.get('commonUtils.runtime.diagnostics.privacy')
        if privacy is not None:
            if privacy.protected():
                message = f'{getattr(context, "category", None) or "qt"}: {privacy.WITHHELD}'
            else:
                message = privacy.private_values.scrub(message)
        if previous is not None:
            previous(kind, context, message)
        else:
            sys.stderr.write(message + '\n')

    previous = _api.qInstallMessageHandler(handler)
    _installed = handler
    return handler
