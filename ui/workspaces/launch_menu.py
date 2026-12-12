"""One "+" menu for workspaces whose tabs are folders: open, create, clone, recent.

Repository, project and library tools offer different actions, but present
them in the same order with the same wording so every "+" reads alike:

    Open <Noun>…
    New <Noun>… (or a tool-specific title such as Init Repository…)
    Clone <Noun>…              (only when the tool can clone)
    ── Recent ──
    ★ pinned entries first, then recent ones; missing folders are disabled
    More…                      (when the list is longer than the menu shows)
    ── management actions ──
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

from dataclasses import dataclass, field
from typing import Callable, Iterable
from .. import pyside as qt

RECENT_LIMIT = 8


@dataclass(frozen=True)
class LaunchItem:
    """A remembered folder: ``detail`` (usually its path) becomes the tooltip."""
    title: str
    callback: Callable[[], object]
    detail: str = ''
    pinned: bool = False
    available: bool = True


@dataclass
class LaunchMenuSpec:
    noun: str
    open: Callable[[], object] | None = None
    create: Callable[[], object] | None = None
    create_title: str | None = None
    clone: Callable[[], object] | None = None
    recent: Callable[[], Iterable[LaunchItem]] | None = None
    recent_title: str = 'Recent'
    more: Callable[[], object] | None = None
    actions: list[tuple[str, Callable[[], object]]] = field(default_factory=list)


def build_launch_menu(spec, parent=None, *, limit=RECENT_LIMIT):
    menu = qt.QMenu(parent)
    menu.setToolTipsVisible(True)
    menu.setAccessibleName(f'Open or create a {spec.noun.lower()}')
    if spec.open is not None:
        menu.addAction(f'Open {spec.noun}…', spec.open)
    if spec.create is not None:
        menu.addAction(spec.create_title or f'New {spec.noun}…', spec.create)
    if spec.clone is not None:
        menu.addAction(f'Clone {spec.noun}…', spec.clone)
    if spec.recent is not None:
        menu.addSection(spec.recent_title)
        items = sorted(spec.recent(), key=lambda item: not item.pinned)
        for item in items[:limit]:
            title = ('★ ' if item.pinned else '') + item.title
            action = menu.addAction(title if item.available else f'{title} (missing)', item.callback)
            action.setEnabled(item.available)
            action.setToolTip(item.detail or item.title)
        if not items:
            menu.addAction(f'No recent {spec.noun.lower()} yet').setEnabled(False)
        elif len(items) > limit and spec.more is not None:
            menu.addAction('More…', spec.more)
    if spec.actions:
        menu.addSeparator()
        for title, callback in spec.actions:
            menu.addAction(title, callback)
    return menu


def popup_launch_menu(spec, parent, position=None):
    """Show the menu at ``position`` (default: the pointer) and retire it when it closes."""
    menu = build_launch_menu(spec, parent)
    menu.aboutToHide.connect(menu.deleteLater)
    menu.popup(position if position is not None else qt.QCursor.pos())
    return menu
