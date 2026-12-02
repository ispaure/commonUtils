"""Route authenticated end-to-end TLS streams through an opaque room relay."""

import asyncio
import base64
from dataclasses import dataclass, field
from hashlib import sha256
from hmac import compare_digest
from importlib.resources import files
import json
import os
import re
import secrets
import ssl
from urllib.parse import urlsplit


from .relay_websocket import RECORD_LIMIT, RelayWebSocket
from .stream import FRAGMENT_SIZE, IO_TIMEOUT, close_stream, protocol_stream


HEADER_LIMIT = 192
ROUTE_TIMEOUT = 12
SECRET_SIZE = 32
FINGERPRINT_SIZE = 32
AUTH_OK = b"CATCADE-AUTH-1\x00"


def hex_id(value, size=32):
    return bool(re.fullmatch(rb"[a-f0-9]{%d}" % size, value))


@dataclass(frozen=True)
class RelayInvite:
    room: bytes
    certificate: bytes = field(repr=False)
    secret: bytes = field(repr=False)
    fingerprint: bytes = field(default=b"", repr=False)

    @property
    def certificate_pin(self):
        return self.fingerprint or sha256(self.certificate).digest()

    @property
    def token(self):
        room = bytes.fromhex(self.room.decode("ascii"))
        return base64.urlsafe_b64encode(room + self.secret + self.certificate_pin).decode("ascii").rstrip("=")

    @classmethod
    def from_token(cls, token):
        if not re.fullmatch(r"[A-Za-z0-9_-]{107}", token):
            raise ValueError("Invalid online invite.")
        payload = base64.urlsafe_b64decode(token + "=")
        result = cls(payload[:16].hex().encode("ascii"), b"", payload[16:16 + SECRET_SIZE],
                     payload[-FINGERPRINT_SIZE:])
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

    async def route(self, command, room, *args):
        context = self.trust
        if context is None:
            import certifi
            context = ssl.create_default_context(cafile=certifi.where())
            context.minimum_version = ssl.TLSVersion.TLSv1_3
        async with asyncio.timeout(ROUTE_TIMEOUT + 1):
            reader, writer = await self._open(context, room)
            try:
                writer.write(b" ".join((b"CATCADE1", command, room, *args)) + b"\n")
                await writer.drain()
                if await reader.readline() != b"OK\n":
                    raise ValueError("The online room is unavailable or full.")
                return reader, writer
            except BaseException:
                await close_stream(writer)
                raise


def configured_relay(package, variable):
    address = os.environ.get(variable)
    if not address:
        config = files(package).joinpath("online_relay.json")
        if not config.is_file():
            return None
        address = json.loads(config.read_text(encoding="utf-8"))["address"]
    return RelayEndpoint.parse(address)


class EncryptedChannel:
    """Use OpenSSL TLS 1.3 end to end, with the relay carrying only TLS records."""

    def __init__(self, reader, writer, context, *, host, socket_mode=False, limit=65536):
        self.reader, self.writer = reader, writer
        self.socket_mode, self.limit = socket_mode, limit
        self.incoming, self.outgoing = ssl.MemoryBIO(), ssl.MemoryBIO()
        self.tls = context.wrap_bio(self.incoming, self.outgoing, server_side=host)
        self.stream = self.receiver = None

    async def _flush(self):
        if self.outgoing.pending:
            self.writer.write(self.outgoing.read())
            await self.writer.drain()

    async def _drive_read(self, operation):
        while True:
            try:
                result = operation()
            except ssl.SSLWantReadError:
                await self._flush()
                packet = await self.reader.read(FRAGMENT_SIZE)
                if not packet:
                    raise EOFError
                self.incoming.write(packet)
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
            raise OSError("Could not send the encrypted room message.")
        await self._flush()

    async def open(self, invite, *, host):
        try:
            async with asyncio.timeout(ROUTE_TIMEOUT):
                await self._drive_read(self.tls.do_handshake)
                if host:
                    supplied = await self._read_exact(SECRET_SIZE)
                    if not compare_digest(supplied, invite.secret):
                        raise ValueError("This online invite is invalid.")
                    await self._send(AUTH_OK)
                else:
                    certificate = self.tls.getpeercert(binary_form=True)
                    if not certificate or not compare_digest(sha256(certificate).digest(), invite.certificate_pin):
                        raise ValueError("The online room identity does not match the invite.")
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


async def connect_online(relay, invite, *, socket_mode=False, limit=65536):
    try:
        context = _trusted_room(invite)
        reader, writer = await relay.route(b"JOIN", invite.room)
        channel = EncryptedChannel(reader, writer, context, host=False, socket_mode=socket_mode, limit=limit)
        return await channel.open(invite, host=False)
    except (ssl.SSLError, EOFError):
        raise ValueError("Could not verify the private connection. Ask for a fresh invite.") from None
    except OSError:
        raise ValueError("Could not reach the online room. Check your internet connection and try again.") from None


class RelayRoom:
    def __init__(self, relay, context, invite, accept, lost, *, max_links, socket_mode=False, limit=65536):
        self.context = context
        self.invite = invite
        self.token = secrets.token_hex(32).encode("ascii")
        self.relay, self.accept, self.lost = relay, accept, lost
        self.max_links, self.socket_mode, self.limit = max_links, socket_mode, limit
        self.owner = self.watch = None
        self.links = set()
        self.closing = False

    async def start(self):
        try:
            reader, self.owner = await self.relay.route(b"HOST", self.invite.room, self.token)
        except OSError:
            raise ValueError("Could not reach the online relay. Check your internet connection and try again.") from None
        self.watch = asyncio.create_task(self._listen(reader))

    async def _listen(self, reader):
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
        finally:
            if not self.closing:
                await self.lost()

    async def _guest(self, peer):
        channel = None
        try:
            reader, writer = await self.relay.route(b"LINK", self.invite.room, self.token, peer)
            channel = EncryptedChannel(reader, writer, self.context, host=True,
                                       socket_mode=self.socket_mode, limit=self.limit)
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
            await asyncio.gather(self.watch, return_exceptions=True)
        remaining = tuple(self.links)
        for link in remaining:
            link.cancel()
        if remaining:
            await asyncio.gather(*remaining, return_exceptions=True)
