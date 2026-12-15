"""Two-pane list/detail navigation that keeps one sidebar beside pushed pages.

``MultiPaneGeometry`` decides, without a UI toolkit, whether a window shows a
sidebar beside its detail and how wide each pane is, honouring a device fold.
``PersistentSidebar`` (Toga) moves one retained sidebar into whichever page is
on top. Before a Back animation, ``prepare_return`` mounts the sidebar in the
page being revealed and lays that page out at its final width, so the page
slides in already beside the sidebar instead of full width. Until
``finish_return``, the sidebar stays with the revealed page: a layout pass
during the slide (which still sees the outgoing page on top) cannot take it
back.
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

from dataclasses import dataclass

WIDE_WIDTH = 640
MIN_PANE_WIDTH = 240
SIDEBAR_FRACTION = .32
SIDEBAR_RANGE = (240, 320)


@dataclass(frozen=True)
class MultiPaneGeometry:
    """Where a sidebar and its detail go in a window of a given size.

    ``fold`` is any object with ``x``, ``y``, ``width``, ``height`` and
    ``vertical`` (a hinge or display seam), or ``None``. A vertical fold puts
    the sidebar on its leading side; a horizontal fold stacks the sidebar
    above the detail. Without a fold the window shows both panes once it is
    at least ``wide_width`` wide.
    """
    wide: bool
    stacked: bool
    sidebar_width: float
    detail_width: float
    menu_width: float
    gap_x: float
    gap_y: float
    sidebar_height: float | None = None
    detail_height: float | None = None

    @classmethod
    def measure(cls, width, height, fold=None, *, wide_width=WIDE_WIDTH, min_pane=MIN_PANE_WIDTH,
                sidebar_fraction=SIDEBAR_FRACTION, sidebar_range=SIDEBAR_RANGE):
        width, height = max(1, width), max(1, height)
        if fold is not None and fold.vertical:
            wide = min(fold.x, width - fold.x - fold.width) >= min_pane
        else:
            wide = width >= wide_width or fold is not None
        if not wide:
            fold = None
        stacked = fold is not None and not fold.vertical
        lowest, highest = sidebar_range
        sidebar = fold.x if fold is not None and fold.vertical else min(highest, max(lowest, width * sidebar_fraction))
        gap_x = fold.width if fold is not None and fold.vertical else 0
        gap_y = fold.height if stacked else 0
        detail = width - sidebar - gap_x if wide and not stacked else width
        menu = sidebar if wide and not stacked else width
        sidebar_height = detail_height = None
        if stacked and 0 < fold.y <= fold.y + fold.height < height:
            sidebar_height, detail_height = fold.y, height - fold.y - fold.height
        return cls(wide, stacked, sidebar, detail, menu, gap_x, gap_y, sidebar_height, detail_height)

    @property
    def direction(self):
        """Pack direction of a page that holds the sidebar and its detail."""
        return 'column' if self.stacked else 'row'


class PersistentSidebar:
    """One sidebar widget shared by the root panes and each page pushed beside it.

    ``root`` is the root page's pane box, which keeps the sidebar when no page
    is pushed. Pass ``fit(panel, geometry)`` to refit a page's own content (for
    example measured labels) whenever it is revealed at a new detail width.
    """

    def __init__(self, sidebar, root, *, fit=None):
        self.sidebar, self.root, self.fit = sidebar, root, fit
        self.geometry = None
        self._holder = None
        self._returning = None

    @property
    def returning(self):
        """The page a Back animation is revealing, until ``finish_return``; else None."""
        return self._returning

    @property
    def host(self):
        return self.sidebar.parent

    def mount(self, panel, geometry=None):
        """Put the sidebar first in ``panel`` and arrange the panel beside it.

        While a Back animation is in flight, the sidebar stays in the page it
        reveals; mounting it anywhere else then only records ``geometry``.
        """
        from toga.style.pack import COLUMN
        geometry = geometry or self.geometry
        if geometry is None:
            return False
        self.geometry = geometry
        if self._returning is not None and panel is not self._returning:
            return False
        moved = self.sidebar.parent is not panel
        if moved:
            previous = self.sidebar.parent
            if previous is not None:
                previous.remove(self.sidebar)
                if previous is not self.root:
                    previous.style.direction = COLUMN
            panel.insert(0, self.sidebar)
        if panel is not self.root:
            panel.style.direction = self.root.style.direction
        nested = panel is not self.root
        self.sidebar.style.margin_right = geometry.gap_x if nested else 0
        self.sidebar.style.margin_bottom = geometry.gap_y if nested else 0
        return moved

    def prepare_return(self, panel, geometry=None, *, outgoing_size=None):
        """Before Back, give the revealed ``panel`` the sidebar at its final layout.

        The outgoing page keeps a placeholder of ``outgoing_size`` (width,
        height) where the sidebar was, so it does not reflow while it slides
        away. Call ``finish_return`` once the animation ends or is cancelled.
        """
        geometry = geometry or self.geometry
        outgoing = self.sidebar.parent
        self.finish_return()
        if not self.mount(panel, geometry):
            return False
        self._returning = panel
        if outgoing is not None and outgoing is not self.root and outgoing is not panel:
            self._hold_place(outgoing, geometry, outgoing_size)
        if self.fit is not None and panel is not self.root:
            self.fit(panel, geometry)
        layout_now(panel)
        return True

    def finish_return(self):
        """End a prepared return; True when one was prepared.

        Drops the outgoing page's placeholder and lets ``mount`` move the
        sidebar again. Call it when the animation ends or is cancelled.
        """
        holder, self._holder = self._holder, None
        returning, self._returning = self._returning, None
        if holder is not None and holder.parent is not None:
            holder.parent.remove(holder)
        return holder is not None or returning is not None

    def _hold_place(self, outgoing, geometry, size):
        import toga
        from toga.style import Pack
        width, height = size if size is not None else (geometry.sidebar_width, geometry.sidebar_height or 1)
        if geometry.stacked:
            holder = toga.Box(style=Pack(height=max(1, int(height)), margin_bottom=geometry.gap_y))
        else:
            holder = toga.Box(style=Pack(width=max(1, int(width)), margin_right=geometry.gap_x))
        outgoing.style.direction = geometry.direction
        outgoing.insert(0, holder)
        self._holder = holder


def layout_now(widget):
    """Apply a widget's pending Toga layout to its native views immediately.

    UIKit otherwise applies frames of an off-screen page at its next layout
    pass, which for a page revealed by Back is after the slide has started.
    Scroll containers inside the page also defer laying out their content to
    the next run-loop turn, and size it from their own native width, so the
    page's frames are applied first, then each scroll content is laid out at
    its new width and applied too.
    """
    widget.refresh()
    _apply_native_layout(widget)
    scrolls = list(_scroll_containers(widget))
    for scroll in scrolls:
        scroll.content.refresh()
    if scrolls:
        _apply_native_layout(widget)


def _apply_native_layout(widget):
    impl = getattr(widget, '_impl', None)
    container = getattr(impl, 'container', None)
    native = getattr(container, 'native', None)
    if native is not None and type(impl).__module__.startswith('toga_iOS.'):
        native.setNeedsLayout()
        native.layoutIfNeeded()


def _scroll_containers(widget):
    import toga
    pending = [widget]
    while pending:
        current = pending.pop()
        if isinstance(current, toga.ScrollContainer):
            if current.content is not None:
                yield current
                pending.append(current.content)
        else:
            pending.extend(current.children)
