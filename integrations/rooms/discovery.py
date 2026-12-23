"""Browse and advertise local rooms with the system DNS-SD (Bonjour/NSD) services.

The app supplies its DNS-SD service type, such as ``_example._tcp``, and declares
the same type in its iOS ``NSBonjourServices``. A room advertises its name, port
and TXT attributes; ``ip`` always carries the host's address so a guest can join a
hotspot host whose name does not resolve. Apps add their own attributes.
"""

from dataclasses import dataclass, field
from ipaddress import IPv4Address
import re

from .network import discovered_address, host_address, private_endpoint


SERVICE_TYPE = re.compile(r"_[a-z0-9](?:[a-z0-9-]{0,13}[a-z0-9])?\._tcp")
NAME_LIMIT = 64
BROWSE_SECONDS = 8


def service_type(value):
    if not isinstance(value, str) or not SERVICE_TYPE.fullmatch(value):
        raise ValueError("Use a DNS-SD service type such as _example._tcp.")
    return value


@dataclass(frozen=True)
class FoundRoom:
    """A validated advertisement. ``attributes`` holds the other TXT values as sorted pairs."""

    name: str
    address: str
    port: int
    attributes: tuple = field(default=(), repr=False)

    @classmethod
    def checked(cls, name, address, port, attributes=None, *, fallback="Room", validate=private_endpoint,
                loopback=False):
        """Validate an advertisement. Loopback rooms are refused unless ``loopback`` (a host running tests)."""
        address, port = validate(address, port)
        if not loopback and IPv4Address(address).is_loopback:
            raise ValueError("Loopback rooms are joined manually.")
        label = "".join(character for character in str(name) if character.isprintable()).strip()[:NAME_LIMIT]
        values = tuple(sorted((str(key), str(value)) for key, value in (attributes or {}).items() if key != "ip"))
        return cls(label or fallback, address, port, values)

    @property
    def location(self):
        return f"{self.address}:{self.port}"

    def attribute(self, key, default=""):
        return dict(self.attributes).get(key, default)


@dataclass(frozen=True)
class Advertisement:
    """What a host publishes: its name, address, port and extra TXT attributes."""

    name: str
    address: str
    port: int
    attributes: dict = field(default_factory=dict)

    @property
    def record(self):
        return {"ip": self.address, **{str(key): str(value) for key, value in self.attributes.items()}}


@dataclass(frozen=True)
class DiscoveryText:
    """User-facing discovery status, worded for the app's room noun."""

    room: str = "room"
    rooms: str = "rooms"
    unavailable: str = "Local discovery is unavailable. Try a manual connection."

    @property
    def searching(self):
        return f"Looking for {self.rooms} on this network…"

    @property
    def choose(self):
        return f"Choose a {self.room}."

    @property
    def empty(self):
        return f"No {self.rooms} found. Join the host’s Wi-Fi or hotspot, then refresh."


class LanDiscovery:
    """Portable browse state that rejects late native callbacks after a stop.

    ``native`` is a driver from ``native_discovery`` (or None on a desktop host).
    ``changed()`` runs on the event loop after each update. ``found(name, address,
    port, attributes)`` turns an advertisement into the app's room value or raises
    to ignore it; it defaults to ``FoundRoom.checked``. ``validate(address, port,
    bind=False)`` returns ``(address, port)`` or raises for addresses the app refuses.
    ``loopback`` lists and publishes loopback rooms too; drivers already prefer other addresses.
    """

    def __init__(self, native, changed, *, loop=None, found=None, text=DiscoveryText(), timeout=BROWSE_SECONDS,
                 missing_is_error=False, validate=private_endpoint, loopback=False):
        self.native = native
        self.changed = changed
        self.loop = loop
        self.make_found = found or (lambda name, address, port, attributes: FoundRoom.checked(
            name, address, port, attributes, fallback=text.room.capitalize(), validate=validate, loopback=loopback))
        self.text = text
        self.timeout = timeout
        self.missing_is_error = missing_is_error
        self.validate = validate
        self.loopback = loopback
        self.found = {}
        self.token = None
        self.error = ""
        self.searching = False
        self.finish = None

    @property
    def status(self):
        if self.error:
            return self.error
        if self.found:
            return self.text.choose
        return self.text.searching if self.searching else self.text.empty

    def _loop(self):
        if self.loop is None:
            import asyncio

            self.loop = asyncio.get_running_loop()
        return self.loop

    def browse(self):
        self.stop()
        self.found.clear()
        self.error = ""
        self.token = token = object()
        self.searching = True

        def event(key, name=None, address=None, port=None, attributes=None):
            if token is not self.token:
                return
            if key is None:
                self.error = self.text.unavailable
                self.searching = False
            elif name is None:
                if self.found.pop(key, None) is None:
                    return
            else:
                try:
                    room = self.make_found(name, address, port, attributes or {})
                except Exception:  # The app's validator rejects the advertisement in its own terms.
                    return
                if room == self.found.get(key):
                    return
                self.found[key] = room
                self.searching = False
            self.changed()

        self.finish = self._loop().call_later(self.timeout, self._search_finished, token)
        if self.native is None:
            if self.missing_is_error:
                event(None)
            else:
                self._search_finished(token)
            return
        self.changed()
        try:
            self.native.browse(event)
        except (OSError, RuntimeError, ValueError):
            event(None)

    def _search_finished(self, token):
        if token is self.token:
            self.searching = False
            self.changed()

    def stop(self):
        self.token = None
        self.searching = False
        if self.finish:
            self.finish.cancel()
            self.finish = None
        if self.native:
            self.native.stop_browse()

    def host_address(self, routed_address):
        """The hotspot or Wi-Fi address to host on, given the default route's address."""
        if not self.native:
            return routed_address
        try:
            return host_address(self.native.host_interfaces(), routed_address, self.validate)
        except (AttributeError, OSError, RuntimeError):
            return routed_address

    def publish(self, name, address, port, attributes=None):
        """Advertise a room. Hosting still works through its address or invite if DNS-SD fails."""
        if self.native is None:
            return
        try:
            room = FoundRoom.checked(name, address, port, validate=self.validate, loopback=self.loopback)
            self.native.publish(Advertisement(room.name, room.address, room.port, dict(attributes or {})))
        except Exception:  # Includes the app validator's own errors; hosting does not depend on DNS-SD.
            pass

    def unpublish(self):
        if self.native:
            self.native.unpublish()


def native_discovery(app, platform, service, *, label="Room discovery", validate=private_endpoint):
    """The DNS-SD driver for a Toga platform name, or None where the app has none."""
    service = service_type(service)
    if platform == "iOS":
        from .discovery_ios import Bonjour

        return Bonjour(service, validate=validate)
    if platform == "android":
        from .discovery_android import NetworkServices

        return NetworkServices(app._impl.native, app.loop, service, label=label, validate=validate)
    return None


__all__ = ["Advertisement", "DiscoveryText", "FoundRoom", "LanDiscovery", "discovered_address", "native_discovery",
           "service_type"]
