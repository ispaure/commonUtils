"""Render an app-owned invitation as a scannable QR code, plain or in the app's colours."""

from dataclasses import dataclass
from io import BytesIO
from math import sqrt
from struct import pack
from typing import Callable
from zlib import compress, crc32


@dataclass(frozen=True)
class QRBadge:
    """A square mark. '#' is ink, '+' is accent and spaces show the badge's paper."""

    rows: tuple[str, ...]
    paper: str
    ink: str
    accent: str

    def __post_init__(self):
        if not self.rows or any(len(row) != len(self.rows) for row in self.rows):
            raise ValueError("A QR badge is a square grid")


@dataclass(frozen=True)
class QRStyle:
    """Module colours and error correction for ``qr_png``.

    Keep every dark colour at a 5:1 or higher contrast with ``light`` so phone
    cameras still read a tinted code. Level Q leaves headroom for tinted modules
    and glare on a TV or phone screen; level M keeps plain codes smaller.
    """

    dark: str = "#000000"
    light: str = "#ffffff"
    finder_dark: str | None = None
    alignment_dark: str | None = None
    error: str = "M"
    scale: int = 8
    border: int = 4
    rounded: bool = False
    corner_inks: tuple[str, ...] = ()
    badge: QRBadge | None = None
    ink_at: Callable[[float, float], str] | None = None

    @property
    def colors(self):
        colors = {"dark": self.dark, "light": self.light}
        if self.finder_dark:
            colors["finder_dark"] = self.finder_dark
        if self.alignment_dark:
            colors["alignment_dark"] = self.alignment_dark
        return colors


PLAIN = QRStyle()


def qr_png(invite, style=PLAIN):
    import segno

    code = segno.make_qr(invite, error=style.error)
    if style.rounded:
        return _rounded_png(code, style)[0]
    output = BytesIO()
    code.save(output, kind="png", scale=style.scale, border=style.border, **style.colors)
    return output.getvalue()


def qr_frames(invite, style=PLAIN):
    """Render reusable PNG frames with a fixed symbol and a shimmering badge."""
    if not style.rounded or style.badge is None:
        return (qr_png(invite, style),)
    import segno

    return _rounded_png(segno.make_qr(invite, error=style.error), style, animate=True)


def _chunk(kind, data):
    return pack(">I", len(data)) + kind + data + pack(">I", crc32(kind + data))


def _rgb(hex_color):
    color = bytes.fromhex(hex_color.removeprefix("#"))
    if len(color) != 3:
        raise ValueError("Rounded QR colours must be six-digit RGB hex values")
    return color


def _badge_region(modules, data):
    side = len(modules)
    for distance in range(9):
        offsets = ((0, 0),) if distance == 0 else ((0, -distance), (-distance, 0), (distance, 0), (0, distance))
        for size in (7, 9):
            middle = (side - size) // 2
            for dx, dy in offsets:
                x, y = middle + dx, middle + dy
                if min(x, y) < 9 or max(x, y) + size > side - 8:
                    continue
                if all(module in data for row in modules[y:y + size] for module in row[x:x + size]):
                    return x, y, size
    return None


def _rounded_png(code, style, *, animate=False):
    from segno import consts

    border = max(4, style.border)
    scale = style.scale
    width, height = code.symbol_size(scale=scale, border=border)
    paper, ink, finder, alignment = (_rgb(color) for color in
                                     (style.light, style.dark, style.finder_dark or style.dark,
                                      style.alignment_dark or style.dark))
    rows = [bytearray(paper * width) for _ in range(height)]
    side = len(code.matrix)
    gradient = [bytes(round(a + (b - a) * x / (side - 1)) for a, b in zip(ink, finder)) for x in range(side)]

    def paint(x, y, size, radius, color, corners=(True, True, True, True)):
        left, top = round((x + border) * scale), round((y + border) * scale)
        edge = round(size * scale)
        radius *= scale
        for row in range(edge):
            corner = max(0., radius - min(row + .5, edge - row - .5))
            inset = round(radius - sqrt(radius * radius - corner * corner))
            west, east = corners[:2] if row < edge / 2 else corners[2:]
            first, last = inset if west else 0, edge - inset if east else edge
            rows[top + row][3 * (left + first):3 * (left + last)] = color * (last - first)

    def dark(x, y):
        return 0 <= x < side and 0 <= y < side and bool(code.matrix[y][x])

    modules = tuple(code.matrix_iter(border=0, verbose=True))
    for y, row in enumerate(modules):
        for x, module in enumerate(row):
            if module > 255 and module != consts.TYPE_FINDER_PATTERN_DARK:
                radius = .30 if module == consts.TYPE_DATA_DARK else 0.
                color = alignment if module == consts.TYPE_ALIGNMENT_PATTERN_DARK else gradient[x]
                if style.ink_at is not None and module == consts.TYPE_DATA_DARK:
                    color = _rgb(style.ink_at(x / (side - 1), y / (side - 1)))
                west, east = not dark(x - 1, y), not dark(x + 1, y)
                north, south = not dark(x, y - 1), not dark(x, y + 1)
                paint(x, y, 1, radius, color, (north and west, north and east, south and west, south and east))

    last = side - 7
    for corner, (x, y) in enumerate(((0, 0), (last, 0), (0, last))):
        color = _rgb(style.corner_inks[corner]) if corner < len(style.corner_inks) else finder
        paint(x, y, 7, 1.70, color)
        paint(x + 1, y + 1, 5, 1.22, paper)
        paint(x + 2, y + 2, 3, .80, color)

    header = pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)

    def png():
        return (b"\x89PNG\r\n\x1a\n" + _chunk(b"IHDR", header)
                + _chunk(b"IDAT", compress(b"".join(b"\0" + row for row in rows))) + _chunk(b"IEND", b""))

    data = {consts.TYPE_DATA_DARK, consts.TYPE_DATA_LIGHT}
    if style.badge is not None and (region := _badge_region(modules, data)):
        badge = style.badge
        x, y, size = region
        paint(x, y, size, size / 2, paper)
        paint(x + .75, y + .75, size - 1.5, (size - 1.5) / 2, _rgb(badge.paper))
        padding = size * .203
        unit = (size - 2 * padding) / len(badge.rows)
        colors = {"#": _rgb(badge.ink), "+": _rgb(badge.accent)}
        frames = []
        for phase in range(8 if animate else 1):
            for row, cells in enumerate(badge.rows):
                for column, cell in enumerate(cells):
                    if cell not in colors:
                        continue
                    color = colors[cell]
                    if animate:
                        distance = (row + column - phase) % 8
                        glow = .52 if distance == 0 else .20 if distance == 1 else 0.
                        color = bytes(round(channel + (255 - channel) * glow) for channel in color)
                    paint(x + padding + column * unit, y + padding + row * unit, unit, .05, color)
            frames.append(png())
        return tuple(frames)
    return (png(),)
