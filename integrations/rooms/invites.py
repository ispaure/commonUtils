"""Invite links for an app's ``scheme://`` URLs, an optional HTTPS share page and a standard room grammar.

``InviteLinks`` owns the generic part: finding the one invite in pasted text,
wrapping a native link in the app's web page (``https://host/path#<token>``) and
unwrapping web pages and ``scheme://invite/#<token>`` activations. Tokens are
``o<relay token>`` for an online room, ``l<base64url link>`` for any other link, or
an untagged base64url link, which some apps issued before tags existed.

``RoomInvites`` adds the standard link grammar used by Catcade and new apps:
``scheme://join/<ip>:<port>[#key]``, ``scheme://nearby/<id>[#key]`` and
``scheme://online/v3/<token>`` (with the earlier ``v2`` and full-certificate
forms still accepted). Apps with their own grammar use ``InviteLinks`` directly.
"""

import base64
from dataclasses import dataclass, field
import re
from urllib.parse import urlsplit

from .config import invite_page
from .network import private_endpoint
from .relay import LEGACY_SECRET_SIZE, SECRET_SIZE, TOKEN_SIZES, RelayInvite, hex_id


TEXT_LIMIT = 2800
LINK_LIMIT = 1400
_SCHEME = re.compile(r"[a-z][a-z0-9+.-]{0,31}")
_ENCODED = re.compile(r"[A-Za-z0-9_-]{1,512}")
_KEY = re.compile(r"[A-Za-z0-9_-]{43}")
_NEARBY_ROOM = re.compile(r"[0-9a-f]{16}")


def encode_link(link):
    return base64.urlsafe_b64encode(link.encode("ascii")).decode("ascii").rstrip("=")


def decode_link(encoded):
    """The ASCII link in a canonical unpadded base64url token, or ValueError."""
    if not isinstance(encoded, str) or not _ENCODED.fullmatch(encoded):
        raise ValueError("Invalid invite token.")
    try:
        link = base64.urlsafe_b64decode(encoded + "=" * (-len(encoded) % 4)).decode("ascii")
    except (ValueError, UnicodeError):
        raise ValueError("Invalid invite token.") from None
    if encode_link(link) != encoded or any(character.isspace() for character in link):
        raise ValueError("Invalid invite token.")
    return link


class InviteLinks:
    """Wrap and unwrap one app's native invite links.

    ``web`` is the app's HTTPS invite page from its settings (empty shares native
    links). ``tagged`` selects the ``o``/``l`` share tokens; untagged tokens are
    always accepted.
    """

    def __init__(self, scheme, web="", *, tagged=True):
        if not isinstance(scheme, str) or not _SCHEME.fullmatch(scheme):
            raise ValueError("Use a lowercase URL scheme such as example.")
        self.scheme = scheme
        self.native = f"{scheme}://"
        self.activation = f"{scheme}://invite/#"
        self.web = invite_page(web) if web else ""
        self.tagged = tagged

    @property
    def prefixes(self):
        return (self.native, self.web) if self.web else (self.native,)

    def wrap(self, link, *, online_token=None):
        """The text to share for a native link: on the web page when configured, else the link itself."""
        if not self.web:
            return link
        if online_token is not None and self.tagged:
            return self.web + "o" + online_token
        return self.web + ("l" if self.tagged else "") + encode_link(link)

    def unwrap_token(self, token):
        """``("online", relay token)`` or ``("link", native link)`` for the text after ``#``."""
        if (token.startswith("o") and len(token) - 1 in TOKEN_SIZES
                and re.fullmatch(r"[A-Za-z0-9_-]+", token[1:])):
            return "online", token[1:]
        link = decode_link(token[1:] if token.startswith("l") else token)
        if not link.startswith(self.native) or link.startswith(self.activation):
            raise ValueError("Invalid invite token.")
        return "link", link

    def unwrap(self, value):
        """Unwrap a web page or activation URL; a native link is returned unchanged."""
        for prefix in (self.web, self.activation):
            if prefix and value.startswith(prefix):
                return self.unwrap_token(value[len(prefix):])
        if value.startswith(self.native):
            return "link", value
        raise ValueError("Invalid invite link.")

    def find(self, text, *, scanned=False, limit=TEXT_LIMIT):
        """The single invite word in pasted text, or exactly a scanned code.

        Returns None when pasted text holds no invite; raises ValueError for an
        oversized or ambiguous value or a malformed scanned code.
        """
        if not isinstance(text, str) or len(text) > limit:
            raise ValueError("Invalid invite.")
        if scanned:
            if not text.startswith(self.prefixes) or any(character.isspace() for character in text):
                raise ValueError("Invalid invite.")
            return text
        links = [word for word in text.split() if word.startswith(self.prefixes)]
        if len(links) > 1:
            raise ValueError("Invalid invite.")
        return links[0] if links else None

    def activated(self, url):
        """Unwrap an operating-system activation: only the app's web page or ``scheme://invite/#``."""
        if not isinstance(url, str):
            raise ValueError("Invalid invite link.")
        if url.startswith(self.native) and not url.startswith(self.activation):
            raise ValueError("Invalid invite link.")
        return self.unwrap(url)


@dataclass(frozen=True)
class LanInvite:
    """A local room address. ``key`` is the host's invite key, which skips a room password."""

    address: str
    port: int
    key: str = field(default="", repr=False)

    @property
    def location(self):
        return f"{self.address}:{self.port}"


@dataclass(frozen=True)
class NearbyInvite:
    """A Google Nearby room ID and its invite key."""

    room: str
    key: str = field(default="", repr=False)


@dataclass(frozen=True)
class InviteText:
    """Errors shown for invites, worded for the app."""

    app: str = "app"
    room: str = "room"

    @property
    def scan(self):
        return f"Scan a {self.app} {self.room} QR code."

    @property
    def paste(self):
        return f"Paste one full {self.app} invite."

    @property
    def online(self):
        return f"Paste the full {self.app} online invite."

    @property
    def activation(self):
        return f"Open a full {self.app} invitation from the host."

    address = "Paste an address with its port, such as 192.168.1.4:4242."


class RoomInvites:
    """The standard room grammar for one app.

    ``endpoint(address, port)`` validates a local address and returns
    ``(address, port)``; the default accepts private IPv4 rooms.
    """

    def __init__(self, scheme, web="", *, text=InviteText(), endpoint=private_endpoint):
        self.links = InviteLinks(scheme, web, tagged=True)
        self.text = text
        self.endpoint = endpoint
        native = self.links.native
        self.join_prefix = native + "join/"
        self.nearby_prefix = native + "nearby/"
        self.online_prefix = native + "online/"
        self.compact_prefix = native + "online/v3/"
        self.legacy_compact_prefix = native + "online/v2/"
        self._address = re.compile(rf"(?:{re.escape(self.join_prefix)})?([0-9.]+):([0-9]+)", re.ASCII)

    @property
    def scheme(self):
        return self.links.scheme

    @property
    def web(self):
        return self.links.web

    # Links -----------------------------------------------------------------------------------------------------
    def address_link(self, address, port):
        address, port = self.endpoint(address, port)
        return f"{self.join_prefix}{address}:{port}"

    def compact_link(self, invite):
        prefix = self.compact_prefix if len(invite.secret) == SECRET_SIZE else self.legacy_compact_prefix
        return prefix + invite.token

    def link(self, invite):
        if isinstance(invite, LanInvite):
            return self.address_link(invite.address, invite.port) + (f"#{invite.key}" if invite.key else "")
        if isinstance(invite, NearbyInvite):
            return self.nearby_prefix + invite.room + (f"#{invite.key}" if invite.key else "")
        if isinstance(invite, RelayInvite):
            if not invite.certificate or len(invite.secret) != LEGACY_SECRET_SIZE:
                return self.compact_link(invite)
            payload = base64.urlsafe_b64encode(invite.secret + invite.certificate).decode("ascii").rstrip("=")
            return f"{self.online_prefix}{invite.room.decode('ascii')}#{payload}"
        raise TypeError("Not a room invite.")

    def scan_code(self, invite):
        """The short QR payload: the compact online link or the plain local link."""
        return self.compact_link(invite) if isinstance(invite, RelayInvite) else self.link(invite)

    def share(self, invite):
        token = invite.token if isinstance(invite, RelayInvite) else None
        return self.links.wrap(self.link(invite), online_token=token)

    # Parsing ---------------------------------------------------------------------------------------------------
    def parse_online(self, value):
        """A ``scheme://online/...`` link in any issued form."""
        error = self.text.online
        try:
            if not isinstance(value, str) or len(value) > LINK_LIMIT:
                raise ValueError
            value = value.strip()
            for prefix, size in ((self.compact_prefix, 64), (self.legacy_compact_prefix, 107)):
                if value.startswith(prefix):
                    token = value.removeprefix(prefix)
                    if len(token) != size:
                        raise ValueError
                    return RelayInvite.from_token(token)
            link = urlsplit(value)
            room = link.path.removeprefix("/").encode("ascii")
            if (link.scheme != self.scheme or link.netloc != "online" or link.query or not hex_id(room)
                    or not re.fullmatch(r"[A-Za-z0-9_-]+", link.fragment)):
                raise ValueError
            payload = base64.b64decode(link.fragment + "=" * (-len(link.fragment) % 4), altchars=b"-_",
                                       validate=True)
            if not LEGACY_SECRET_SIZE + 220 <= len(payload) <= LEGACY_SECRET_SIZE + 900:
                raise ValueError
            return RelayInvite(room, payload[LEGACY_SECRET_SIZE:], payload[:LEGACY_SECRET_SIZE])
        except (ValueError, UnicodeError):
            raise ValueError(error) from None

    def address_endpoint(self, value):
        """``(address, port)`` from a pasted ``address:port`` or local link; share text may surround it."""
        if not isinstance(value, str):
            self.endpoint(value, 0)
        matches = [self._address.fullmatch(part) for part in value.split()]
        matches = [match for match in matches if match is not None]
        if len(matches) != 1:
            raise ValueError(self.text.address)
        return self.endpoint(*matches[0].groups())

    def scanned_endpoint(self, code):
        if (not isinstance(code, str) or len(code) > 64 or not code.startswith(self.join_prefix)
                or any(letter.isspace() for letter in code)):
            raise ValueError(self.text.scan)
        return self.address_endpoint(code)

    def _native(self, link, error):
        if link.startswith(self.online_prefix):
            return self.parse_online(link)
        locator, marker, key = link.partition("#")
        if marker and not _KEY.fullmatch(key):
            raise ValueError(error)
        if locator.startswith(self.join_prefix):
            return LanInvite(*self.scanned_endpoint(locator), key)
        room = locator.removeprefix(self.nearby_prefix)
        if locator.startswith(self.nearby_prefix) and _NEARBY_ROOM.fullmatch(room):
            return NearbyInvite(room, key)
        raise ValueError(error)

    def _unwrapped(self, value, error):
        try:
            kind, payload = self.links.unwrap(value)
        except ValueError:
            raise ValueError(error) from None
        if kind == "online":
            try:
                return RelayInvite.from_token(payload)
            except ValueError:
                raise ValueError(self.text.online) from None
        if not payload.startswith((self.join_prefix, self.nearby_prefix, self.online_prefix)):
            raise ValueError(error)
        return self._native(payload, error)

    def parse(self, value, *, scanned=False, invite_only=False):
        """The invite in a scanned code, a pasted share or link, or (unless ``invite_only``) an address."""
        error = self.text.scan if scanned else self.text.paste
        try:
            link = self.links.find(value, scanned=scanned, limit=2 * LINK_LIMIT)
        except ValueError:
            raise ValueError(error) from None
        if link is None:
            if invite_only:
                raise ValueError(error)
            return LanInvite(*self.address_endpoint(value))
        return self._unwrapped(link, error)

    def activated(self, url):
        """The invite in an operating-system activation URL."""
        try:
            self.links.activated(url)
        except ValueError:
            raise ValueError(self.text.activation) from None
        return self._unwrapped(url, self.text.scan)
