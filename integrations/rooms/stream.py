"""Translate an authenticated, ordered message link into a private stream."""

import asyncio
from contextlib import suppress
import errno
import socket

IO_TIMEOUT = 5


# Nearby Connections byte payloads top out at 32 KiB. A lobby snapshot or
# media record can be larger, so the stream always sends bounded fragments.
FRAGMENT_SIZE = 16 * 1024


class PeerStream:
    def __init__(self, bridge, send, disconnect):
        self.bridge = bridge
        self.loop = asyncio.get_running_loop()
        self.disconnect = disconnect
        self.pump = self.loop.create_task(self._send(send))
        self.pump.add_done_callback(self._closed)

    @classmethod
    async def open(cls, send, disconnect, *, limit=65536):
        stream, local = cls.open_socket(send, disconnect)
        local.setblocking(False)
        try:
            reader, writer = await asyncio.open_connection(sock=local, limit=limit)
        except BaseException:
            local.close()
            stream.abort()
            raise
        return stream, reader, writer

    @classmethod
    def open_socket(cls, send, disconnect):
        """Return an event-loop bridge and a socket for a synchronous protocol."""
        local, bridge = socket.socketpair()
        bridge.setblocking(False)
        return cls(bridge, send, disconnect), local

    async def receive(self, chunk):
        """Deliver one ordered fragment. The caller serializes receives per peer."""
        if not 1 <= len(chunk) <= FRAGMENT_SIZE:
            self.abort()
            raise ValueError("Invalid nearby data fragment.")
        if self.pump.done():
            return
        try:
            await asyncio.wait_for(self.loop.sock_sendall(self.bridge, chunk), IO_TIMEOUT)
        except OSError as exc:
            # The lobby may have closed its read half while a final reply is
            # still queued in the other direction. Let the pump drain it.
            if exc.errno not in (errno.EPIPE, errno.ECONNRESET):
                self.abort()
        except TimeoutError:
            self.abort()

    async def _send(self, send):
        try:
            while chunk := await self.loop.sock_recv(self.bridge, FRAGMENT_SIZE):
                await asyncio.wait_for(send(chunk), IO_TIMEOUT)
        except (OSError, TimeoutError):
            pass

    def _closed(self, task):
        self.bridge.close()
        self.disconnect()
        if not task.cancelled():
            task.result()

    def remote_closed(self):
        """Expose EOF without discarding fragments already accepted locally."""
        with suppress(OSError):
            self.bridge.shutdown(socket.SHUT_WR)
        self.pump.cancel()

    def abort(self):
        self.bridge.close()
        self.pump.cancel()


async def close_stream(writer):
    writer.close()
    try:
        await asyncio.wait_for(writer.wait_closed(), IO_TIMEOUT)
    except (TimeoutError, OSError):
        writer.transport.abort()


async def protocol_stream(send, disconnect, *, socket_mode, limit):
    if socket_mode:
        stream, local = PeerStream.open_socket(send, disconnect)
        return stream, (local,)
    stream, reader, writer = await PeerStream.open(send, disconnect, limit=limit)
    return stream, (reader, writer)
