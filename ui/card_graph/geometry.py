"""Card bounds and arrowhead geometry in the host's coordinate space."""

from math import hypot
from types import MappingProxyType


PORTS = MappingProxyType({'top': (.5, 0), 'right': (1, .5), 'bottom': (.5, 1), 'left': (0, .5)})
CARD_RADIUS = 10


def port(rect, side):
    """Return a side midpoint on an (x, y, width, height) rectangle."""
    x, y, width, height = rect
    across, down = PORTS[side]
    return x + width * across, y + height * down


def arrowhead(start, tip, length, half_width):
    """Return the tip and the two corners of an oriented triangular arrowhead."""
    x, y = tip
    dx, dy = x - start[0], y - start[1]
    distance = hypot(dx, dy)
    dx, dy = (dx / distance, dy / distance) if distance else (1, 0)
    base_x, base_y = x - length * dx, y - length * dy
    nx, ny = -dy * half_width, dx * half_width
    return tip, (base_x + nx, base_y + ny), (base_x - nx, base_y - ny)
