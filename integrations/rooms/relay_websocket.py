"""Expose an ordered byte stream over the relay's binary WebSocket messages."""

import asyncio


RECORD_LIMIT = 32768


class RelayWebSocket:
    def __init__(self, socket):
        self.socket = socket
        self.transport = socket.transport
        self.received = b""
        self.outgoing = []
        self.sending = asyncio.Lock()
        self.closing = None

    async def _message(self):
        from websockets.exceptions import ConnectionClosed

        try:
            packet = await self.socket.recv()
        except ConnectionClosed:
            return b""
        if not isinstance(packet, bytes) or not packet:
            raise OSError("The relay returned an invalid WebSocket message.")
        return packet

    async def readline(self):
        packet = await self._message()
        if packet and (not packet.endswith(b"\n") or packet.count(b"\n") != 1):
            raise OSError("The relay returned an invalid routing message.")
        return packet

    async def read(self, size):
        if not self.received:
            self.received = await self._message()
        packet, self.received = self.received[:size], self.received[size:]
        return packet

    def write(self, data):
        self.outgoing.append(data)

    async def drain(self):
        from websockets.exceptions import ConnectionClosed

        async with self.sending:
            queued, self.outgoing = self.outgoing, []
            try:
                for packet in queued:
                    for offset in range(0, len(packet), RECORD_LIMIT):
                        await self.socket.send(packet[offset:offset + RECORD_LIMIT])
            except ConnectionClosed as exc:
                raise ConnectionError("The online relay connection closed.") from exc

    def close(self):
        if self.closing is None:
            self.closing = asyncio.create_task(self.socket.close())

    async def wait_closed(self):
        if self.closing:
            await asyncio.shield(self.closing)
