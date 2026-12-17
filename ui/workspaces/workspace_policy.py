"""Optional container policies; legacy Workspace constructors keep their behavior."""

# ----------------------------------------------------------------------------------------------------------------------
# AUTHORSHIP INFORMATION - THIS FILE BELONGS TO MARC-ANDRE VOYER HELPER FUNCTIONS CODEBASE

__author__ = 'Marc-André Voyer'
__copyright__ = 'Copyright (C) 2020-2026, Marc-André Voyer'
__license__ = "MIT License"
__maintainer__ = 'Marc-André Voyer'
__email__ = 'marcandre.voyer@gmail.com'
__status__ = 'Production'

# ----------------------------------------------------------------------------------------------------------------------

from dataclasses import dataclass

from .tab_metrics import PRIMARY_TABS


@dataclass(frozen=True)
class WorkspacePolicy:
    allow_last_tab_detach: bool = True
    show_single_tab_in_main: bool = True
    show_single_tab_in_detached: bool = True
    detached_title: str = '{title}'
    max_tabs: int | None = None
    minimum_main_tabs: int = 0
    minimum_detached_tabs: int = 0
    allow_detach: bool = True
    placements: tuple[str, ...] = ('tabs', 'left', 'right')
    max_groups: int | None = None
    allow_new_tabs: bool = True
    header_height: int = PRIMARY_TABS.height
    # 'view' honors the view's cooperative background-retirement declaration.
    # 'visible' keeps pending views attached until their worker finishes.
    close_strategy: str = 'view'
    split_pane_width: int | None = None

    def __post_init__(self):
        if self.split_pane_width is not None and self.split_pane_width < 1:
            raise ValueError('Split pane width must be positive')
        if self.close_strategy not in ('view', 'visible'):
            raise ValueError('Unsupported workspace close strategy')
        if self.minimum_main_tabs < 0 or self.minimum_detached_tabs < 0:
            raise ValueError('A minimum tab count cannot be negative')
        if self.header_height < 1 or self.max_groups is not None and self.max_groups < 1:
            raise ValueError('Header height and group capacity must be positive')
        if not set(self.placements) <= {'tabs', 'left', 'right'}:
            raise ValueError('Unsupported workspace placement')


def header_visible(policy, count, detached):
    return count > 1 or count == 1 and (
        policy.show_single_tab_in_detached if detached else policy.show_single_tab_in_main)
