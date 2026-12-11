"""Chevron arrows for stylesheet-styled combo boxes, spin boxes and menu buttons.

A stylesheet that restyles a combo box's frame but not its ::drop-down makes
Qt draw a bevelled legacy arrow button. Stylesheet arrows need image files, so
this writes small SVG chevrons in the theme's colours and returns the rules
that use them.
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

from pathlib import Path

_SHAPES = {'down': 'M2 4 L6 8 L10 4', 'up': 'M2 8 L6 4 L10 8'}


def chevron_files(directory, text, muted):
    """Write the chevrons once per colour; return their paths by name."""
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    paths = {}
    for name, shape in _SHAPES.items():
        for suffix, colour in (('', text), ('-disabled', muted)):
            path = directory / f'{name}{suffix}-{colour.lstrip("#")}.svg'
            if not path.exists():
                path.write_text('<svg xmlns="http://www.w3.org/2000/svg" width="12" height="12" viewBox="0 0 12 12">'
                                f'<path d="{shape}" fill="none" stroke="{colour}" stroke-width="1.6" '
                                'stroke-linecap="round" stroke-linejoin="round"/></svg>')
            paths[name + suffix] = path.as_posix()
    return paths


def chevron_stylesheet(directory, text, muted):
    """Flat drop-down areas and chevron arrows; colours are #RRGGBB strings."""
    p = chevron_files(directory, text, muted)
    return f'''
        QComboBox {{ padding-right: 26px; }}
        QComboBox::drop-down {{ subcontrol-origin: padding; subcontrol-position: center right; width: 22px;
            border: none; background: transparent; }}
        QComboBox::down-arrow {{ image: url({p['down']}); width: 12px; height: 12px; }}
        QComboBox::down-arrow:disabled {{ image: url({p['down-disabled']}); }}
        QComboBox::down-arrow:on {{ image: url({p['up']}); }}
        QAbstractSpinBox {{ padding-right: 20px; }}
        QAbstractSpinBox::up-button, QAbstractSpinBox::down-button {{ subcontrol-origin: border; width: 18px;
            border: none; background: transparent; }}
        QAbstractSpinBox::up-button {{ subcontrol-position: top right; margin-top: 2px; }}
        QAbstractSpinBox::down-button {{ subcontrol-position: bottom right; margin-bottom: 2px; }}
        QAbstractSpinBox::up-button:hover, QAbstractSpinBox::down-button:hover {{
            background: palette(midlight); border-radius: 4px; }}
        QAbstractSpinBox::up-arrow {{ image: url({p['up']}); width: 10px; height: 10px; }}
        QAbstractSpinBox::down-arrow {{ image: url({p['down']}); width: 10px; height: 10px; }}
        QAbstractSpinBox::up-arrow:disabled, QAbstractSpinBox::up-arrow:off {{ image: url({p['up-disabled']}); }}
        QAbstractSpinBox::down-arrow:disabled, QAbstractSpinBox::down-arrow:off {{ image: url({p['down-disabled']}); }}
        QToolButton[popupMode="InstantPopup"] {{ padding-right: 16px; }}
        QPushButton::menu-indicator, QToolButton::menu-indicator {{ image: url({p['down']}); width: 10px;
            height: 10px; subcontrol-position: right center; subcontrol-origin: padding; }}
        QPushButton::menu-indicator:disabled, QToolButton::menu-indicator:disabled {{
            image: url({p['down-disabled']}); }}
    '''
