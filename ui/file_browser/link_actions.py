"""An application-local picked source shared by all reusable browser views."""

# ----------------------------------------------------------------------------------------------------------------------
# AUTHORSHIP INFORMATION - THIS FILE BELONGS TO MARC-ANDRE VOYER HELPER FUNCTIONS CODEBASE

__author__ = 'Marc-André Voyer'
__copyright__ = 'Copyright (C) 2020-2026, Marc-André Voyer'
__license__ = "MIT License"
__maintainer__ = 'Marc-André Voyer'
__email__ = 'marcandre.voyer@gmail.com'
__status__ = 'Production'

# ----------------------------------------------------------------------------------------------------------------------

import os
from pathlib import Path
from .. import pyside as qt

SOURCE_PROPERTY = 'commonUtilsLinkSource'


def picked_source():
    value = qt.QApplication.instance().property(SOURCE_PROPERTY)
    return Path(value) if value else None


def pick_source(path):
    source = Path(path).resolve(strict=True)
    if not source.is_file() and not source.is_dir():
        raise ValueError('Pick a regular file or folder')
    qt.QApplication.instance().setProperty(SOURCE_PROPERTY, str(source))


def cancel_source():
    qt.QApplication.instance().setProperty(SOURCE_PROPERTY, None)


def add_link_menu(menu, browser, selection, directory, mutating):
    """One Make Link submenu: pick a source, then create links to it elsewhere."""
    from ..menus import menu_group
    source = picked_source()
    if len(selection) != 1 and source is None:
        return None
    links = qt.QMenu('Make Link', menu)
    menu.addMenu(links)
    menu._link_menu = links

    def action(title, callback, enabled=True):
        item = links.addAction(title)
        item.setEnabled(enabled)
        item.triggered.connect(lambda checked=False: browser._run(callback))
        return item
    if len(selection) == 1:
        action(f'Use “{selection[0].path.name}” as Link Source',
               lambda: pick_source(selection[0].path), not browser.stopping)
    if source is None:
        return links
    if directory is not None:
        available = mutating and source.exists() and Path(directory).is_dir()
        try:
            hard = available and source.is_file() and source.stat().st_dev == Path(directory).stat().st_dev
        except OSError:
            hard = False
        with menu_group(links, f'Link to “{source.name}” Here'):
            action('Symbolic Link', lambda: browser.file_actions.drop_link(source, directory, 'symbolic'), available)
            if source.is_file():
                action('Hard Link', lambda: browser.file_actions.drop_link(source, directory, 'hard'), hard)
            if os.name == 'nt' and source.is_dir():
                action('Junction', lambda: browser.file_actions.drop_link(source, directory, 'junction'), available)
        links.setToolTip(str(source))
    with menu_group(links):
        action('Clear Link Source', cancel_source, not browser.stopping)
    return links
