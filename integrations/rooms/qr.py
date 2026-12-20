"""Render an app-owned invitation as a scannable QR code, plain or in the app's colours."""

from dataclasses import dataclass
from io import BytesIO
from math import sqrt
from struct import pack
from zlib import compress, crc32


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
        return _rounded_png(code, style)
    output = BytesIO()
    code.save(output, kind="png", scale=style.scale, border=style.border, **style.colors)
    return output.getvalue()


def _chunk(kind, data):
    return pack(">I", len(data)) + kind + data + pack(">I", crc32(kind + data))


def _rounded_png(code, style):
    from segno import consts

    border = max(4, style.border)
    scale = style.scale
    width, height = code.symbol_size(scale=scale, border=border)
    paper, ink, finder, alignment = (bytes.fromhex(color.removeprefix("#")) for color in
                                     (style.light, style.dark, style.finder_dark or style.dark,
                                      style.alignment_dark or style.dark))
    if any(len(color) != 3 for color in (paper, ink, finder, alignment)):
        raise ValueError("Rounded QR colours must be six-digit RGB hex values")
    rows = [bytearray(paper * width) for _ in range(height)]
    side = len(code.matrix)
    gradient = [bytes(round(a + (b - a) * x / (side - 1)) for a, b in zip(ink, finder)) for x in range(side)]

    def paint(x, y, size, radius, color):
        left, top = (x + border) * scale, (y + border) * scale
        edge = size * scale
        radius *= scale
        for row in range(edge):
            corner = max(0., radius - min(row + .5, edge - row - .5))
            inset = round(radius - sqrt(radius * radius - corner * corner))
            rows[top + row][3 * (left + inset):3 * (left + edge - inset)] = color * (edge - 2 * inset)

    for y, row in enumerate(code.matrix_iter(border=0, verbose=True)):
        for x, module in enumerate(row):
            if module > 255 and module != consts.TYPE_FINDER_PATTERN_DARK:
                radius = .30 if module == consts.TYPE_DATA_DARK else 0.
                color = alignment if module == consts.TYPE_ALIGNMENT_PATTERN_DARK else gradient[x]
                paint(x, y, 1, radius, color)

    last = side - 7
    for x, y in ((0, 0), (last, 0), (0, last)):
        paint(x, y, 7, 1.20, finder)
        paint(x + 1, y + 1, 5, .80, paper)
        paint(x + 2, y + 2, 3, .55, finder)

    header = pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n" + _chunk(b"IHDR", header)
            + _chunk(b"IDAT", compress(b"".join(b"\0" + row for row in rows))) + _chunk(b"IEND", b""))
