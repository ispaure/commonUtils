"""Local IPv4 endpoints, the host's Wi-Fi or hotspot address, and the active local network.

``private_endpoint`` is the default address policy for local rooms: private,
link-local or loopback IPv4 only. Apps with another policy pass their own
validator wherever one is accepted; it returns ``(address, port)`` or raises.
"""

from ctypes import CDLL, POINTER, Structure, byref, c_char_p, c_int, c_uint, c_ubyte, c_void_p
from ipaddress import IPv4Address, IPv4Interface, IPv4Network
import socket
import sys


LOCAL_NETWORKS = tuple(map(IPv4Network, (
    "127.0.0.0/8", "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "169.254.0.0/16",
)))
# Android names a tethering interface by its role; Wi-Fi and Ethernet join a shared LAN.
ANDROID_HOTSPOT = ("ap", "softap", "swlan", "tether")
ANDROID_LAN = ("wlan", "wlp", "wifi", "eth")


class AddressError(ValueError):
    """An address or port a local room cannot use. ``code`` is ``"address"`` or ``"port"``."""

    MESSAGES = {
        "address": "Enter a private Wi-Fi or loopback IPv4 address.",
        "port": "Enter a port from 1 to 65535.",
    }

    def __init__(self, code):
        self.code = code
        super().__init__(self.MESSAGES[code])


def private_endpoint(address, port, *, bind=False):
    """``(address, port)`` for a private IPv4 room; port 0 is accepted only when binding."""
    try:
        ip = IPv4Address(address.strip())
        if not any(ip in network for network in LOCAL_NETWORKS):
            raise ValueError
    except (AttributeError, ValueError):
        raise AddressError("address") from None
    if isinstance(port, str):
        port = port.strip()
        if not (1 <= len(port) <= 5 and port.isascii() and port.isdigit()):
            raise AddressError("port")
        port = int(port)
    if type(port) is not int or not (0 if bind else 1) <= port <= 65535:
        raise AddressError("port")
    return str(ip), port


def _usable(address, validate):
    try:
        address, _ = validate(address, 0, bind=True)
    except Exception:  # The validator owns its error types; any rejection skips the address.
        return None
    return None if IPv4Address(address).is_loopback else address


def suggested_address(validate=private_endpoint):
    """Ask the routing table for a local IPv4 address without sending a packet."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as route:
            route.connect(("192.0.2.1", 9))
            address = route.getsockname()[0]
        return validate(address, 0, bind=True)[0]
    except Exception:
        return ""


def discovered_address(addresses, validate=private_endpoint):
    """The first advertised IPv4 address a guest can join, skipping loopback and malformed values."""
    for candidate in addresses:
        if isinstance(candidate, str) and (address := _usable(candidate, validate)):
            return address
    return None


def host_address(interfaces, routed_address, validate=private_endpoint):
    """Prefer the hotspot-facing address even when cellular owns the default route.

    ``interfaces`` holds ``(kind, address)`` pairs with kind ``"hotspot"`` or ``"lan"``.
    """
    available = {"hotspot": [], "lan": []}
    for kind, address in interfaces:
        if kind in available and (address := _usable(address, validate)):
            available[kind].append(address)
    for choices in available.values():
        if choices:
            return routed_address if routed_address in choices else choices[0]
    return routed_address


class _InterfaceAddress(Structure):
    pass


_InterfacePointer = POINTER(_InterfaceAddress)
_InterfaceAddress._fields_ = [
    ("next", _InterfacePointer), ("name", c_char_p), ("flags", c_uint),
    ("address", POINTER(c_ubyte)), ("netmask", c_void_p), ("destination", c_void_p), ("data", c_void_p),
]


def apple_interfaces():
    """``(kind, address)`` for each IPv4 address on a Wi-Fi/Ethernet or hotspot bridge interface.

    Darwin reports the interface type in its AF_LINK ``sockaddr_dl`` record. Match
    that record with its IPv4 entries without relying on BSD interface names.
    """
    lookup = CDLL(None)
    lookup.getifaddrs.argtypes = [POINTER(_InterfacePointer)]
    lookup.getifaddrs.restype = c_int
    lookup.freeifaddrs.argtypes = [_InterfacePointer]
    lookup.freeifaddrs.restype = None
    first = _InterfacePointer()
    if lookup.getifaddrs(byref(first)):
        return []
    af_link, up, loopback = 18, 0x1, 0x8
    link_types = {0xd1: "hotspot", 0x6: "lan"}  # IFT_BRIDGE and IFT_ETHER
    types, addresses = {}, []
    try:
        current = first
        while current:
            record = current.contents
            if record.address and record.flags & up and not record.flags & loopback:
                length, family = record.address[0], record.address[1]
                if family == af_link and length >= 5:
                    types[record.name] = link_types.get(record.address[4])
                elif family == socket.AF_INET and length >= 8:
                    addresses.append((record.name, ".".join(map(str, record.address[4:8]))))
            current = record.next
    finally:
        lookup.freeifaddrs(first)
    return [(types[name], address) for name, address in addresses if types.get(name)]


def android_interfaces():
    """``(kind, address)`` for each IPv4 address on a tethering, Wi-Fi or Ethernet interface."""
    from java.net import Inet4Address, NetworkInterface, SocketException

    candidates = []
    try:
        interfaces = NetworkInterface.getNetworkInterfaces()
    except SocketException:
        return candidates
    while interfaces is not None and interfaces.hasMoreElements():
        network = interfaces.nextElement()
        name = str(network.getName())
        try:
            available = network.isUp() and not network.isLoopback()
        except SocketException:
            continue
        if not available:
            continue
        if name.startswith(ANDROID_HOTSPOT):
            kind = "hotspot"
        elif name.startswith(ANDROID_LAN):
            kind = "lan"
        else:
            continue
        addresses = network.getInetAddresses()
        while addresses.hasMoreElements():
            address = addresses.nextElement()
            if isinstance(address, Inet4Address):
                candidates.append((kind, str(address.getHostAddress())))
    return candidates


def host_interfaces(platform):
    """The candidate host interfaces for a Toga platform name; empty elsewhere."""
    if platform == "iOS":
        return apple_interfaces()
    if platform == "android":
        return android_interfaces()
    return []


def _object(receiver, selector):
    # Some UIKit builds expose Objective-C properties to Rubicon as bound methods.
    from rubicon.objc import ObjCInstance, objc_id, send_message

    return ObjCInstance(send_message(receiver, selector, restype=objc_id))


class NetworkMonitor:
    """Follow the Wi-Fi, Ethernet or hotspot network a local room is using.

    ``current()`` returns ``(generation, IPv4Interface)`` or None. On iOS the
    generation increases when the system path changes (``CURoomNetwork``, which
    the app compiles from ``native/ios/RoomNetwork.m``); on Android it is the
    network handle or hotspot interface name. Close the monitor when done.
    """

    def __init__(self, app):
        self.app = app
        self.observer = None
        if sys.platform == "ios":
            from rubicon.objc import ObjCClass

            self.observer = ObjCClass("CURoomNetwork").new()

    def current(self, address=None):
        if self.observer is not None:
            result = (_object(self.observer, "network") if address is None
                      else self.observer.networkForAddress_(str(address)))
            if result:
                generation, ip, mask = str(result).split("/")
                return generation, IPv4Interface(f"{ip}/{mask}")
            return None
        return self._android(address)

    def _android(self, address):
        from android.net import NetworkCapabilities
        from java.net import Inet4Address, NetworkInterface, SocketException

        manager = self.app._impl.native.getSystemService("connectivity")

        def on_network(network):
            if network is None:
                return None
            caps = manager.getNetworkCapabilities(network)
            props = manager.getLinkProperties(network)
            if caps is None or props is None or not any(caps.hasTransport(kind) for kind in (
                NetworkCapabilities.TRANSPORT_WIFI, NetworkCapabilities.TRANSPORT_ETHERNET
            )):
                return None
            for link in props.getLinkAddresses().toArray():
                ip = link.getAddress()
                if isinstance(ip, Inet4Address) and not ip.isLoopbackAddress():
                    interface = IPv4Interface(f"{ip.getHostAddress()}/{link.getPrefixLength()}")
                    if address is None or interface.ip == address:
                        return network.getNetworkHandle(), interface
            return None

        active = manager.getActiveNetwork()
        if result := on_network(active):
            return result
        for network in manager.getAllNetworks():
            if network != active and (result := on_network(network)):
                return result
        # A phone hosting a hotspot can have cellular as its default route.
        try:
            interfaces = NetworkInterface.getNetworkInterfaces()
            while interfaces is not None and interfaces.hasMoreElements():
                network = interfaces.nextElement()
                name = str(network.getName())
                if not name.startswith(ANDROID_HOTSPOT) or not network.isUp():
                    continue
                for link in network.getInterfaceAddresses().toArray():
                    ip = link.getAddress()
                    if isinstance(ip, Inet4Address) and not ip.isLoopbackAddress():
                        interface = IPv4Interface(f"{ip.getHostAddress()}/{link.getNetworkPrefixLength()}")
                        if address is None or interface.ip == address:
                            return name, interface
        except SocketException:
            pass
        return None

    def close(self):
        if self.observer is not None:
            self.observer.close()
