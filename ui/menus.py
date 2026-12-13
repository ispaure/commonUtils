"""Context-menu groups: dividers and titled sections that every desktop style shows."""

# ----------------------------------------------------------------------------------------------------------------------
# AUTHORSHIP INFORMATION - THIS FILE BELONGS TO MARC-ANDRE VOYER HELPER FUNCTIONS CODEBASE

__author__ = 'Marc-André Voyer'
__copyright__ = 'Copyright (C) 2020-2026, Marc-André Voyer'
__license__ = "MIT License"
__maintainer__ = 'Marc-André Voyer'
__email__ = 'marcandre.voyer@gmail.com'
__status__ = 'Production'

# ----------------------------------------------------------------------------------------------------------------------

from contextlib import contextmanager

from . import pyside as qt

HEADER_PROPERTY = 'commonUtilsMenuHeader'


def is_header(action):
    return bool(action.property(HEADER_PROPERTY))


def header_title(action):
    return action.property(HEADER_PROPERTY) or ''


def section_header(title, parent):
    """A small, inert heading. QMenu.addSection titles are dropped by the macOS style."""
    # Escape ampersands so titles such as "Books & Comics" are not read as mnemonics.
    action = qt.QAction(title.replace('&', '&&'), parent)
    action.setEnabled(False)
    action.setProperty(HEADER_PROPERTY, title)
    font = qt.QFont(action.font())
    font.setBold(True)
    size = font.pointSizeF()
    if size > 0:
        font.setPointSizeF(max(size - 2, 9))
    action.setFont(font)
    return action


@contextmanager
def menu_group(menu, title=None):
    """Collect the actions added inside the block as one group.

    A divider separates the group from earlier entries and an optional title
    heads it. Groups that end up empty add nothing, so callers can add
    conditional entries without tracking separators themselves.
    """
    start = len(menu.actions())
    yield menu
    added = menu.actions()[start:]
    first = next((action for action in added if not action.isSeparator()), None)
    if first is None:
        for action in added:
            menu.removeAction(action)
        return
    if start and not menu.actions()[start - 1].isSeparator():
        menu.insertSeparator(added[0])
    if title:
        menu.insertAction(added[0], section_header(title, menu))


def copy_actions(source, target):
    """Mirror a context menu in another menu, such as a menu-bar submenu."""
    for action in source.actions():
        if action.isSeparator():
            target.addSeparator()
        elif is_header(action):
            target.addAction(section_header(header_title(action), target))
        else:
            target.addAction(action)


def action_titles(menu):
    """Visible structure for tests and diagnostics: '---' dividers, '# Title' headers."""
    titles = []
    for action in menu.actions():
        if not action.isVisible():
            continue
        if action.isSeparator():
            titles.append('---')
        elif is_header(action):
            titles.append('# ' + header_title(action))
        elif action.menu() is not None:
            titles.append(action.text() + ' ▸')
        else:
            titles.append(action.text())
    return titles
