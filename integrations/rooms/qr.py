"""Render an app-owned invitation as a scannable QR code, plain or in the app's colours."""

from dataclasses import dataclass
from io import BytesIO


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

    output = BytesIO()
    code = segno.make_qr(invite, error=style.error)
    code.save(output, kind="png", scale=style.scale, border=style.border, **style.colors)
    return output.getvalue()
