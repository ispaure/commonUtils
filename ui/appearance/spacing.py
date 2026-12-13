"""Named desktop spacing, so layout density can change in one place.

Qt layouts take spacing and margins in device-independent pixels. Use these
names instead of bare numbers in ``setSpacing`` and ``setContentsMargins``.
The scale is the one panels already use; values off the scale stay literal
until a design decision puts them on it.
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

# Gaps between neighbouring widgets, smallest to largest.
NONE = 0      # Flush: stacked chrome, splitters, edge-to-edge rows.
HAIRLINE = 2  # A label and its caption; icon and its text.
TIGHT = 4     # Buttons in one toolbar group; compact rows.
NORMAL = 6    # Controls in an ordinary row or footer.
RELAXED = 8   # Separate controls that should read as distinct.
GROUP = 12    # Between groups inside one panel.
SECTION = 16  # Between sections or cards on a page.


def margins(left, top=None, right=None, bottom=None):
    """Return ``setContentsMargins`` arguments: one value for all sides,
    two for horizontal and vertical, or all four.
    """
    if top is None:
        return left, left, left, left
    if right is None:
        return left, top, left, top
    return left, top, right, bottom


NO_MARGINS = margins(NONE)
