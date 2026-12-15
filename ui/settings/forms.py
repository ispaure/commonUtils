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


def reset_button(label, *, stored, reset, on_error=None, parent=None):
    """The ↶ reset-to-default button of one instantly saved setting.

    It shows while ``stored()`` is true, a value the person chose, even one
    equal to the default, and is hidden with its space kept while the setting
    follows its default, so the row never shifts. Clicking calls ``reset()``,
    which removes the stored value and shows the default, then refreshes;
    ``OSError``/``ValueError`` go to ``on_error`` when given. Call the
    returned button's ``refresh()`` after adding it to a layout and after
    other saves.
    """
    button = qt.QToolButton(parent)
    button.setText('↶')
    button.setToolTip('Use the default')
    button.setAccessibleName(f'Reset {label} to default')
    policy = button.sizePolicy()
    policy.setRetainSizeWhenHidden(True)
    button.setSizePolicy(policy)

    def refresh():
        chosen = bool(stored())
        button.setEnabled(chosen)
        # A parentless widget made visible opens as a window; place it first.
        if button.parentWidget() is not None:
            button.setVisible(chosen)

    def clicked(checked=False):
        try:
            reset()
        except (OSError, ValueError) as error:
            if on_error is None:
                raise
            on_error(error)
        refresh()

    button.clicked.connect(clicked)
    button.refresh = refresh
    refresh()
    return button
