"""Forward opaque room TLS streams between a host and its invited guests.

Run it as a self-hosted alternative to the Cloudflare Worker:
``python -m commonUtils.integrations.rooms.relay_server --certificate fullchain.pem --key privkey.pem``.
"""

import argparse
import asyncio
from collections import Counter
from contextlib import suppress
from dataclasses import dataclass, field
from hmac import compare_digest
import secrets
import ssl

from .relay import HEADER_LIMIT, ROUTE_TIMEOUT, ROUTE_VERSION, hex_id
from .stream import close_stream


IDLE_TIMEOUT = 90
ROOM_LIFETIME = 12 * 60 * 60
# One host and up to seven guests share a room, as on the Cloudflare Worker.
MAX_GUESTS = 7


@dataclass
class Room:
    owner: asyncio.StreamWriter
    token: bytes
    guests: dict = field(default_factory=dict)


class Relay:
    def __init__(self, *, max_rooms=128, max_guests=MAX_GUESTS):
        self.rooms = {}
        self.max_guests = max_guests
        self.connections = 0
        self.by_ip = Counter()
        self.max_rooms = max_rooms

    async def serve(self, reader, writer):
        ip, *_ = writer.get_extra_info("peername")
        if self.by_ip[ip] >= 32 or self.connections >= self.max_rooms * (2 * self.max_guests + 1) + 32:
            writer.close()
            return
        self.connections += 1
        self.by_ip[ip] += 1
        try:
            header = await asyncio.wait_for(reader.readline(), ROUTE_TIMEOUT)
            fields = header.rstrip(b"\n").split(b" ")
            if (len(header) > HEADER_LIMIT or not header.endswith(b"\n") or len(fields) < 3
                    or fields[0] != ROUTE_VERSION or not hex_id(fields[2])):
                return
            _, action, room_id, *args = fields
            if action == b"HOST" and len(args) == 1 and hex_id(args[0], 64):
                await self._host(reader, writer, room_id, args[0])
            elif action == b"JOIN" and not args:
                await self._guest(reader, writer, self.rooms.get(room_id))
            elif action == b"LINK" and len(args) == 2:
                await self._link(reader, writer, self.rooms.get(room_id), *args)
        except (OSError, ValueError, EOFError):
            pass
        finally:
            self.connections -= 1
            self.by_ip[ip] -= 1
            if not self.by_ip[ip]:
                del self.by_ip[ip]
            await close_stream(writer)

    async def _host(self, reader, writer, key, token):
        if key in self.rooms or len(self.rooms) >= self.max_rooms:
            writer.write(b"UNAVAILABLE\n")
            await writer.drain()
            return
        room = self.rooms[key] = Room(writer, token)
        try:
            writer.write(b"OK\n")
            await writer.drain()
            await asyncio.wait_for(reader.read(1), ROOM_LIFETIME)
        finally:
            self.rooms.pop(key, None)
            for connection, stop in room.guests.values():
                if not connection.done():
                    connection.cancel()
                if not stop.done():
                    stop.set_result(None)

    async def _guest(self, reader, writer, room):
        if not room or len(room.guests) >= self.max_guests:
            writer.write(b"UNAVAILABLE\n")
            await writer.drain()
            return
        peer = secrets.token_hex(16).encode("ascii")
        loop = asyncio.get_running_loop()
        pair = loop.create_future()
        stop = loop.create_future()
        room.guests[peer] = (pair, stop)
        try:
            room.owner.write(b"GUEST " + peer + b"\n")
            await asyncio.wait_for(room.owner.drain(), ROUTE_TIMEOUT)
            host_reader, host_writer = await asyncio.wait_for(pair, ROUTE_TIMEOUT)
            writer.write(b"OK\n")
            await asyncio.wait_for(writer.drain(), ROUTE_TIMEOUT)

            tasks = {asyncio.create_task(self._copy(reader, host_writer)),
                     asyncio.create_task(self._copy(host_reader, writer))}
            try:
                await asyncio.wait(tasks | {stop}, return_when=asyncio.FIRST_COMPLETED)
            finally:
                for task in tasks:
                    task.cancel()
                await asyncio.gather(*tasks, return_exceptions=True)
        finally:
            if not stop.done():
                stop.set_result(None)
            room.guests.pop(peer, None)

    async def _copy(self, reader, writer):
        while data := await asyncio.wait_for(reader.read(16384), IDLE_TIMEOUT):
            writer.write(data)
            await asyncio.wait_for(writer.drain(), ROUTE_TIMEOUT)

    async def _link(self, reader, writer, room, token, peer):
        if not room or not hex_id(token, 64) or not compare_digest(token, room.token) or not hex_id(peer):
            return
        slot = room.guests.get(peer)
        if not slot or slot[0].done():
            return
        pair, stop = slot
        # Claim the slot before yielding. OK is queued before the guest pipes.
        writer.write(b"OK\n")
        pair.set_result((reader, writer))
        await stop


async def run(host, port, certificate, key, max_rooms, max_guests=MAX_GUESTS):
    tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    tls.minimum_version = ssl.TLSVersion.TLSv1_3
    tls.load_cert_chain(certificate, key)
    service = Relay(max_rooms=max_rooms, max_guests=max_guests)
    server = await asyncio.start_server(service.serve, host, port, ssl=tls, limit=HEADER_LIMIT,
                                        ssl_handshake_timeout=ROUTE_TIMEOUT,
                                        ssl_shutdown_timeout=2)
    async with server:
        await server.serve_forever()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bind", default="0.0.0.0")
    parser.add_argument("--port", default=443, type=int)
    parser.add_argument("--certificate", required=True)
    parser.add_argument("--key", required=True)
    parser.add_argument("--max-rooms", default=128, type=int, choices=range(1, 513), metavar="1–512")
    parser.add_argument("--max-guests", default=MAX_GUESTS, type=int, choices=range(1, 32), metavar="1–31")
    args = parser.parse_args()
    with suppress(KeyboardInterrupt):
        asyncio.run(run(args.bind, args.port, args.certificate, args.key, args.max_rooms, args.max_guests))


if __name__ == "__main__":
    main()
