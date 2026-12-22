"""Route authenticated end-to-end TLS streams through an opaque room relay."""

import asyncio
import base64
from dataclasses import dataclass, field
from hashlib import sha256
from hmac import compare_digest
import re
import secrets
import ssl
from urllib.parse import urlsplit


from .reconnect import ReconnectWindow
from .relay_websocket import RECORD_LIMIT, RelayWebSocket
from .stream import FRAGMENT_SIZE, IO_TIMEOUT, close_stream, protocol_stream


HEADER_LIMIT = 192
ROUTE_TIMEOUT = 12
# 128-bit secrets and certificate pins keep an online QR code at version 5 (37 x 37 modules).
SECRET_SIZE = 16
FINGERPRINT_SIZE = 16
# Earlier hosts issued 256-bit secrets and full SHA-256 pins. Guests still accept them.
LEGACY_SECRET_SIZE = 32
LEGACY_FINGERPRINT_SIZE = 32
ROOM_SIZE = 16
# Token length -> (secret, pin) sizes. The room ID always takes the first 16 bytes.
TOKEN_SIZES = {64: (SECRET_SIZE, FINGERPRINT_SIZE), 107: (LEGACY_SECRET_SIZE, LEGACY_FINGERPRINT_SIZE)}
# The broker and handshake identifiers keep their original Catcade values for compatibility.
AUTH_OK = b"CATCADE-AUTH-1\x00"
ROUTE_VERSION = b"CATCADE1"


def hex_id(value, size=32):
    return bool(re.fullmatch(rb"[a-f0-9]{%d}" % size, value))


def new_room_id():
    return secrets.token_hex(ROOM_SIZE).encode("ascii")


@dataclass(frozen=True)
class RelayInvite:
    """A relay room ID, the guest secret and the host certificate or its pin.

    A 16-byte secret issues the compact v3 token (64 characters); a 32-byte
    secret issues the earlier 107-character form. Both parse.
    """

    room: bytes
    certificate: bytes = field(repr=False)
    secret: bytes = field(repr=False)
    fingerprint: bytes = field(default=b"", repr=False)

    @classmethod
    def issue(cls, certificate, *, secret_size=SECRET_SIZE, fingerprint=b""):
        """A fresh room and secret for a host certificate (DER) or an explicit pin."""
        return cls(new_room_id(), certificate, secrets.token_bytes(secret_size), fingerprint)

    @property
    def certificate_pin(self):
        size = FINGERPRINT_SIZE if len(self.secret) == SECRET_SIZE else LEGACY_FINGERPRINT_SIZE
        return self.fingerprint or sha256(self.certificate).digest()[:size]

    def pins(self, certificate):
        pin = self.certificate_pin
        return bool(pin) and compare_digest(sha256(certificate).digest()[:len(pin)], pin)

    @property
    def token(self):
        room = bytes.fromhex(self.room.decode("ascii"))
        return base64.urlsafe_b64encode(room + self.secret + self.certificate_pin).decode("ascii").rstrip("=")

    @classmethod
    def from_token(cls, token):
        sizes = TOKEN_SIZES.get(len(token)) if isinstance(token, str) else None
        if sizes is None or not re.fullmatch(r"[A-Za-z0-9_-]+", token):
            raise ValueError("Invalid online invite.")
        secret_size, pin_size = sizes
        payload = base64.urlsafe_b64decode(token + "=" * (-len(token) % 4))
        result = cls(payload[:ROOM_SIZE].hex().encode("ascii"), b"", payload[ROOM_SIZE:ROOM_SIZE + secret_size],
                     payload[-pin_size:])
        if result.token != token:
            raise ValueError("Invalid online invite.")
        return result


@dataclass(frozen=True)
class RelayEndpoint:
    hostname: str
    port: int = 443
    trust: ssl.SSLContext | None = field(default=None, repr=False)
    websocket: bool = False

    @classmethod
    def parse(cls, address):
        try:
            websocket = address.startswith("wss://")
            endpoint = urlsplit(address if websocket else f"//{address}")
            if (not endpoint.hostname or endpoint.username or endpoint.password
                    or endpoint.path not in (("", "/") if websocket else ("",))
                    or endpoint.query or endpoint.fragment):
                raise ValueError
            port = endpoint.port if endpoint.port is not None else 443
            if port == 0:
                raise ValueError
            return cls(endpoint.hostname, port, websocket=websocket)
        except ValueError:
            raise ValueError("Enter a relay hostname or a secure WebSocket relay URL.") from None

    async def _open(self, context, room):
        if not self.websocket:
            return await asyncio.open_connection(
                self.hostname, self.port, ssl=context, server_hostname=self.hostname, limit=HEADER_LIMIT)
        from websockets.asyncio.client import connect
        from websockets.exceptions import InvalidHandshake

        name = f"[{self.hostname}]" if ":" in self.hostname else self.hostname
        url = f"wss://{name}:{self.port}/v1/{room.decode('ascii')}"
        try:
            socket = await connect(url, ssl=context, compression=None, proxy=None, max_size=RECORD_LIMIT,
                                   max_queue=8, open_timeout=ROUTE_TIMEOUT, close_timeout=2)
        except InvalidHandshake as exc:
            raise ConnectionError("Could not open the relay WebSocket.") from exc
        stream = RelayWebSocket(socket)
        return stream, stream

    async def route(self, command, room, *args, noun="room"):
        context = self.trust
        if context is None:
            import certifi
            context = ssl.create_default_context(cafile=certifi.where())
            context.minimum_version = ssl.TLSVersion.TLSv1_3
        async with asyncio.timeout(ROUTE_TIMEOUT + 1):
            reader, writer = await self._open(context, room)
            try:
                writer.write(b" ".join((ROUTE_VERSION, command, room, *args)) + b"\n")
                await writer.drain()
                if await reader.readline() != b"OK\n":
                    raise ValueError(f"The online {noun} is unavailable or full.")
                return reader, writer
            except BaseException:
                await close_stream(writer)
                raise


class EncryptedChannel:
    """Use OpenSSL TLS 1.3 end to end, with the relay carrying only TLS records."""

    def __init__(self, reader, writer, context, *, host, socket_mode=False, limit=65536, noun="room"):
        self.reader, self.writer, self.noun = reader, writer, noun
        self.socket_mode, self.limit = socket_mode, limit
        self.incoming, self.outgoing = ssl.MemoryBIO(), ssl.MemoryBIO()
        self.tls = context.wrap_bio(self.incoming, self.outgoing, server_side=host)
        self.stream = self.receiver = None

    async def _flush(self):
        if self.outgoing.pending:
            self.writer.write(self.outgoing.read())
            await self.writer.drain()

    async def _drive_read(self, operation):
        retried = False
        while True:
            try:
                result = operation()
            except ssl.SSLWantReadError:
                await self._flush()
                packet = await self.reader.read(FRAGMENT_SIZE)
                if not packet:
                    raise EOFError
                self.incoming.write(packet)
                retried = False
            except ssl.SSLError:
                # OpenSSL's error queue is per thread, and CPython 3.12 reads it after a
                # read that only wants more data without clearing it first. An error left
                # by unrelated work (OpenSSL 3.0 leaves one when a client SSLContext is
                # made) then ends a healthy link. Raising consumed it; a real failure repeats.
                if retried:
                    raise
                retried = True
            else:
                await self._flush()
                return result

    async def _read_exact(self, size):
        data = bytearray()
        while len(data) < size:
            piece = await self._drive_read(lambda: self.tls.read(size - len(data)))
            if not piece:
                raise EOFError
            data.extend(piece)
        return bytes(data)

    async def _send(self, data):
        if self.tls.write(data) != len(data):
            raise OSError(f"Could not send the encrypted {self.noun} message.")
        await self._flush()

    async def open(self, invite, *, host):
        try:
            async with asyncio.timeout(ROUTE_TIMEOUT):
                await self._drive_read(self.tls.do_handshake)
                if host:
                    supplied = await self._read_exact(len(invite.secret))
                    if not compare_digest(supplied, invite.secret):
                        raise ValueError("This online invite is invalid.")
                    await self._send(AUTH_OK)
                else:
                    certificate = self.tls.getpeercert(binary_form=True)
                    if not certificate or not invite.pins(certificate):
                        raise ValueError(f"The online {self.noun} identity does not match the invite.")
                    await self._send(invite.secret)
                    if await self._read_exact(len(AUTH_OK)) != AUTH_OK:
                        raise ValueError("This online invite is invalid.")
            self.stream, connection = await protocol_stream(self._send, self.writer.close,
                                                            socket_mode=self.socket_mode, limit=self.limit)
            self.receiver = asyncio.create_task(self._receive())
            return connection
        except BaseException:
            await close_stream(self.writer)
            raise

    async def _receive(self):
        try:
            while packet := await self._drive_read(lambda: self.tls.read(FRAGMENT_SIZE)):
                await self.stream.receive(packet)
        except (OSError, EOFError):
            pass
        finally:
            self.stream.remote_closed()
            await close_stream(self.writer)

    async def close(self):
        if self.stream:
            await asyncio.wait((self.stream.pump,), timeout=IO_TIMEOUT)
        await close_stream(self.writer)
        if self.receiver:
            await asyncio.gather(self.receiver, return_exceptions=True)


def _trusted_room(invite):
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.minimum_version = ssl.TLSVersion.TLSv1_3
    context.check_hostname = False
    if invite.certificate:
        context.load_verify_locations(cadata=ssl.DER_cert_to_PEM_cert(invite.certificate))
    else:
        # TLS still verifies proof of the certificate's private key. The exact
        # certificate hash is checked before the guest secret goes into it.
        context.verify_mode = ssl.CERT_NONE
    return context


async def connect_online(relay, invite, *, socket_mode=False, limit=65536, noun="room", app=""):
    """Join a relay room. ``noun`` and ``app`` word the errors, such as "lobby" and "Catcade"."""
    try:
        context = _trusted_room(invite)
        reader, writer = await relay.route(b"JOIN", invite.room, noun=noun)
        channel = EncryptedChannel(reader, writer, context, host=False, socket_mode=socket_mode, limit=limit,
                                   noun=noun)
        return await channel.open(invite, host=False)
    except (ssl.SSLError, EOFError):
        fresh = f"a fresh {app} invite" if app else "a fresh invite"
        raise ValueError(f"Could not verify the private connection. Ask for {fresh}.") from None
    except OSError:
        raise ValueError(f"Could not reach the online {noun}. Check your internet connection and try again.") from None


class RelayRoom:
    """Host ``invite.room`` on a relay and hand each verified guest to ``accept``.

    ``accept(reader, writer)`` (or ``accept(socket)`` with ``socket_mode``) receives
    a guest; ``lost()`` is awaited when the relay drops the room before ``close()``.
    """

    def __init__(self, relay, context, invite, accept, lost, *, max_links, socket_mode=False, limit=65536,
                 noun="room"):
        self.context = context
        self.invite = invite
        self.token = secrets.token_hex(32).encode("ascii")
        self.relay, self.accept, self.lost = relay, accept, lost
        self.max_links, self.socket_mode, self.limit, self.noun = max_links, socket_mode, limit, noun
        self.owner = self.watch = None
        self.links = set()
        self.closing = False

    async def start(self):
        try:
            reader, self.owner = await self.relay.route(b"HOST", self.invite.room, self.token, noun=self.noun)
        except OSError:
            raise ValueError("Could not reach the online relay. Check your internet connection and try again.") from None
        self.watch = asyncio.create_task(self._listen(reader))

    async def _listen(self, reader):
        while not self.closing:
            await self._forward_guests(reader)
            await close_stream(self.owner)
            self.owner = None
            retry = ReconnectWindow(30)
            while not self.closing and (timeout := await retry.next_attempt()):
                try:
                    async with asyncio.timeout(timeout):
                        reader, self.owner = await self.relay.route(b"HOST", self.invite.room, self.token, noun=self.noun)
                except (OSError, ValueError, TimeoutError):
                    continue
                break
            if self.owner is None:
                if not self.closing:
                    await self.lost()
                return

    async def _forward_guests(self, reader):
        try:
            while line := await reader.readline():
                command, _, peer = line.rstrip(b"\n").partition(b" ")
                if command != b"GUEST" or not hex_id(peer) or len(line) > HEADER_LIMIT:
                    break
                if len(self.links) < self.max_links:
                    link = asyncio.create_task(self._guest(peer))
                    self.links.add(link)
                    link.add_done_callback(self.links.discard)
        except (OSError, ValueError):
            pass

    async def _guest(self, peer):
        channel = None
        try:
            reader, writer = await self.relay.route(b"LINK", self.invite.room, self.token, peer, noun=self.noun)
            channel = EncryptedChannel(reader, writer, self.context, host=True,
                                       socket_mode=self.socket_mode, limit=self.limit, noun=self.noun)
            connection = await channel.open(self.invite, host=True)
            try:
                self.accept(*connection)
            except BaseException:
                connection[-1].close()
                raise
            await channel.receiver
        except (ValueError, OSError, EOFError):
            pass
        finally:
            if channel:
                await channel.close()

    async def close(self):
        self.closing = True
        if self.links:
            await asyncio.wait(tuple(self.links), timeout=IO_TIMEOUT)
        if self.owner:
            await close_stream(self.owner)
        if self.watch and self.watch is not asyncio.current_task():
            self.watch.cancel()
            await asyncio.gather(self.watch, return_exceptions=True)
        remaining = tuple(self.links)
        for link in remaining:
            link.cancel()
        if remaining:
            await asyncio.gather(*remaining, return_exceptions=True)
