"""The host's invite card: connection details beside the invite QR code."""

import toga
from toga.style import Pack

from ....integrations.rooms.qr import PLAIN, qr_png


class InviteCode:
    """Render the QR image for the current invite once and reuse it until the invite changes."""

    def __init__(self, style=PLAIN, *, render=qr_png):
        self.style = style
        self.render = render
        self.link = self.image = None

    def image_for(self, link):
        if link != self.link or self.image is None:
            self.link, self.image = link, toga.Image(self.render(link, self.style))
        return self.image

    def view(self, link, *, size=128, alt_text="Invitation QR code"):
        view = toga.ImageView(self.image_for(link), style=Pack(width=size, height=size))
        view.alt_text = alt_text
        return view

    def clear(self):
        self.link = self.image = None


def invite_card(theme, details, code=None, *, gap=12):
    """A row with the ``details`` column, flexible, and the optional QR ``code`` view at its end."""
    column = theme.column(*details)
    column.style.flex = 1
    row = toga.Box(children=[column, code] if code is not None else [column],
                   style=Pack(direction="row", gap=gap, align_items="center"))
    return row
