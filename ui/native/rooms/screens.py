"""The host and join choices, discovery list and connecting view shared by room apps.

An app supplies a ``RoomTheme`` (its own button, text and panel factories) and
``RoomStrings`` (its room noun and labels). The builders return ordinary Toga
widgets that the app places in its own page, navigation and scroll container.
"""

from dataclasses import dataclass, replace
from functools import partial

import toga


# Button roles: "primary" is the main action, "choice" a method tile, "quiet" a secondary action.
# Text roles: "heading", "body", "status" and "detail".
def _plain_button(text, handler, role):
    return toga.Button(text, on_press=handler)


def _plain_text(text, role):
    label = toga.Label(text)
    if role == "heading":
        label.style.update(font_size=19, font_weight="bold")
    return label


def _plain_column(*children):
    from toga.style import Pack

    return toga.Box(children=list(children), style=Pack(direction="column", gap=8))


@dataclass(frozen=True)
class RoomTheme:
    """Widget factories: ``button(text, handler, role)``, ``text(text, role)``, ``panel(*widgets)``."""

    button: object = _plain_button
    text: object = _plain_text
    panel: object = _plain_column
    column: object = _plain_column
    # Wraps the connecting view, for example in the app's paper or card surface.
    surface: object = None


@dataclass(frozen=True)
class RoomChoice:
    """One method on the host or join page. ``key`` is wifi, nearby, online, scan or paste."""

    key: str
    title: str
    description: str = ""


@dataclass(frozen=True)
class RoomStrings:
    """The labels for one app. Defaults use "room"; an app can pass ``room="lobby", rooms="lobbies"``."""

    room: str = "room"
    rooms: str = "rooms"
    wifi: str = "Local Wi-Fi"
    nearby: str = "Google Nearby"
    online: str = "Online"
    host_online: str = "Host online"
    scan: str = "Scan QR code"
    paste: str = "Paste invite"
    paste_description: str = "Use a shared invite, including for online play."
    cancel: str = "Cancel"
    refresh: str = "Refresh"
    manual: str = "Manual connection"
    manual_description: str = "Enter the host’s IP address and port."
    host_wifi_description: str = "For players on the same Wi-Fi network or hotspot."
    host_nearby_description: str = "For players nearby without a shared network."
    host_online_description: str = "For players on different networks. Share a private invite."
    join_nearby_description: str = "Find players nearby without a shared network."
    nearby_hint: str = ""

    @property
    def join_wifi_description(self):
        return f"Find {self.rooms} on the same Wi-Fi network or hotspot."

    @property
    def nearby_host_hint(self):
        return self.nearby_hint or f"Ask the host to open a Google Nearby {self.room}."

    def host_choices(self, *, nearby=False, online=False):
        choices = [RoomChoice("wifi", self.wifi, self.host_wifi_description)]
        if nearby:
            choices.append(RoomChoice("nearby", self.nearby, self.host_nearby_description))
        if online:
            choices.append(RoomChoice("online", self.host_online, self.host_online_description))
        return choices

    def join_choices(self, *, scan=True, nearby=False):
        """Scan first, then paste, local Wi-Fi and Google Nearby."""
        choices = [RoomChoice("scan", self.scan)] if scan else []
        choices += [RoomChoice("paste", self.paste, self.paste_description),
                    RoomChoice("wifi", self.wifi, self.join_wifi_description)]
        if nearby:
            choices.append(RoomChoice("nearby", self.nearby, self.join_nearby_description))
        return choices

    def with_values(self, **values):
        return replace(self, **values)


def choice_widgets(theme, choices, handlers):
    """A primary button for a choice without a description, else a panel with its tile and description."""
    widgets = []
    for choice in choices:
        handler = handlers[choice.key]
        if choice.description:
            widgets.append(theme.panel(theme.button(choice.title, handler, "choice"),
                                       theme.text(choice.description, "body")))
        else:
            widgets.append(theme.button(choice.title, handler, "primary"))
    return widgets


def fill_rows(theme, rows, entries, select, *, detail=None):
    """Replace ``rows``' children with one button per ``(label, value)`` entry.

    ``select(widget, value)`` runs on press. ``detail(value)`` may return a short
    caption, such as "Password required", shown beneath that entry.
    """
    rows.clear()
    for text, value in entries:
        choice = theme.button(text, partial(select, value=value), "primary")
        caption = detail(value) if detail else ""
        rows.add(theme.panel(choice, theme.text(caption, "detail")) if caption else choice)
    return rows


def found_entries(found):
    """``(name, room)`` for discovered rooms, sorted by name and then address."""
    return [(room.name, room) for room in sorted(found.values(), key=lambda room: (room.name.casefold(),
                                                                                   room.location))]


def nearby_entries(found):
    """``(name, (room, name))`` for Google Nearby results, sorted by name."""
    return [(name, (room, name)) for room, name in sorted(set(found.values()), key=lambda item: item[1].casefold())]


def connecting_view(theme, message, cancel=None, *, cancel_label="Cancel", progress=True):
    """A heading, an optional indeterminate bar and a Cancel button for ``cancel``; returns ``(view, bar)``."""
    bar = toga.ProgressBar(max=None, running=True) if progress else None
    contents = [theme.text(message, "heading")]
    if bar is not None:
        contents.append(bar)
    if cancel is not None:
        contents.append(theme.button(cancel_label, cancel, "choice"))
    view = theme.column(*contents)
    return (theme.surface(view) if theme.surface else view), bar
