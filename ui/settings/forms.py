"""One construction point for desktop settings forms (label beside control).

Settings panels and dialogs that lay out labelled controls use ``settings_form``
rather than a bare ``QFormLayout``, so density, alignment and growth can be
changed for every desktop settings row in one place. By default the form
keeps Qt's platform layout, so swapping it in does not move anything.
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

# Field growth choices; ``None`` keeps the platform default.
GROW = 'grow'
NATURAL = 'natural'
_GROWTH = {
    GROW: qt.QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow,
    NATURAL: qt.QFormLayout.FieldGrowthPolicy.FieldsStayAtSizeHint,
}


def settings_form(parent=None, *, fields=None, margins=None):
    """Return a ``QFormLayout`` for labelled settings rows.

    ``parent`` installs the form on that widget. ``fields`` is ``GROW`` (fields
    fill the width), ``NATURAL`` (fields keep their size hint) or ``None``
    (platform default). ``margins`` is an optional ``(left, top, right, bottom)``.
    """
    form = qt.QFormLayout(parent) if parent is not None else qt.QFormLayout()
    if fields is not None:
        form.setFieldGrowthPolicy(_GROWTH[fields])
    if margins is not None:
        form.setContentsMargins(*margins)
    return form
