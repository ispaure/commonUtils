"""Geometry and palette rules for desktop workspace tabs."""

from dataclasses import dataclass


@dataclass(frozen=True)
class TabMetrics:
    height: int
    button: int
    glyph: int
    icon: int
    padding: int
    indicator: int
    minimum_width: int
    maximum_width: int

    def height_for(self, widget):
        return max(self.height, widget.fontMetrics().height() + self.indicator + 6)

    def tab_style(self, height, minimum, maximum, *, scroller=None):
        padding = 2 * self.padding
        return (
            'QTabBar::tab {'
            f' min-width: {minimum - padding}px; max-width: {maximum - padding}px;'
            f' height: {height - self.indicator}px; padding: 0 {self.padding}px;'
            f' border-bottom: {self.indicator}px solid transparent;'
            ' background: palette(window); color: palette(window-text); }'
            'QTabBar::tab:hover { background: palette(midlight); }'
            'QTabBar::tab:selected { background: palette(base); color: palette(text);'
            ' border-bottom-color: palette(highlight); }'
            'QTabBar::tab:selected:!active { border-bottom-color: palette(mid); }'
            + (f'QTabBar::scroller {{ width: {scroller}px; }}' if scroller is not None else '')
        )


PRIMARY_TABS = TabMetrics(32, 26, 18, 16, 10, 3, 76, 280)
SECONDARY_TABS = TabMetrics(26, 22, 14, 14, 8, 2, 58, 240)

CONTROL_GAP = 2
PRIMARY_CONTROL_SLOT = PRIMARY_TABS.button + CONTROL_GAP

PRIMARY_OVERFLOW_MAXIMUM = 176
