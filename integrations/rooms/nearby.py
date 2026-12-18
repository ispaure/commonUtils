"""Google Nearby discovery and explicitly verified room connections."""

import asyncio
import re
import secrets

from .stream import protocol_stream


def native_nearby(app, platform, service, max_peers):
    if platform == "android":
        from java import jclass

        try:
            bridge = jclass("io.github.ispaure.commonutils.NearbyRoom")(app._impl.native, service, max_peers)
        except ImportError:
            return None

        class Driver:
            def event(self):
                event = bridge.poll()
                if event is None:
                    return None
                return (str(event.type), str(event.endpoint), str(event.value),
                        bytes(event.data) if event.data is not None else None)

            def send(self, endpoint, transfer, data):
                bridge.send(endpoint, transfer, data)

            def __getattr__(self, name):
                return getattr(bridge, name)

        return Driver()
    if platform == "iOS":
        from rubicon.objc import ObjCClass

        try:
            bridge = ObjCClass("CUNearbyRoom").alloc().initWithService_maxPeers_(service, max_peers)
        except NameError:
            return None
        if not bridge.available():
            return None

        class Driver:
            def event(self):
                event = bridge.poll()
                if event is None:
                    return None
                kind, endpoint, value, data = event
                kind = str(kind)
                return kind, str(endpoint), str(value), bytes(data) if kind == "bytes" else None

            def send(self, endpoint, transfer, data):
                bridge.send_transfer_data_(endpoint, transfer, data)

            def request(self, endpoint, label):
                bridge.request_label_(endpoint, label)

            def confirm(self, endpoint, accepted):
                bridge.confirm_accepted_(endpoint, accepted)

            def __getattr__(self, name):
                return getattr(bridge, name)

        return Driver()
    return None


class NearbyRooms:
    def __init__(self, driver, verify, changed, *, socket_mode=False, limit=65536, room_name="room",
                 room_plural="rooms"):
        self.driver = driver
        self.socket_mode = socket_mode
        self.limit = limit
        self.room_name = room_name
        self.searching = f"Looking for Google Nearby {room_plural}…"
        self.verify = verify
        self.changed = changed
        self.mode = None
        self.found = {}
        self.streams = {}
        self.transfers = {}
        self.transfer_id = 0
        self.message = ""
        self.poller = None
        self.started = self.joined = None
        self.endpoint = self.room = None
        self.host = None
        self.questions = set()
        self.prompt_tasks = set()
        self.prompt = asyncio.Lock()
        self.discovery_update = asyncio.Event()

    def browse(self):
        self.stop()
        self.mode = "browse"
        self.message = self.searching
        self.driver.discover()
        self.poller = asyncio.create_task(self._poll())

    async def advertise(self, accept, name):
        self.stop()
        self.host = accept
        self.mode = "host"
        self.started = asyncio.get_running_loop().create_future()
        self.room = secrets.token_hex(8)
        self.driver.advertise(f"{self.room} {name}")
        self.poller = asyncio.create_task(self._poll())
        try:
            await asyncio.wait_for(self.started, 45)
        except TimeoutError:
            self.stop()
            raise ValueError("Google Nearby didn’t start. Check Bluetooth and permissions.") from None
        except BaseException:
            self.stop()
            raise

    async def pair(self, room, label):
        """Resolve the same public room after an endpoint ID or radio changes."""
        if self.mode != "browse":
            self.browse()
        try:
            async with asyncio.timeout(45):
                while not (endpoint := next((key for key, data in self.found.items() if data[0] == room), None)):
                    if not self.poller or self.poller.done():
                        raise ValueError(self.message or f"That nearby {self.room_name} is unavailable.")
                    await self.discovery_update.wait()
                    self.discovery_update.clear()
                self.endpoint = endpoint
                self.joined = asyncio.get_running_loop().create_future()
                self.driver.request(endpoint, label)
                connection = await self.joined
        except (TimeoutError, ValueError, asyncio.CancelledError) as exc:
            if self.endpoint:
                self.driver.disconnect(self.endpoint)
            if isinstance(exc, TimeoutError):
                raise ValueError("Nearby pairing timed out. Try again with both apps open.") from None
            raise
        finally:
            self.joined = self.endpoint = None
        self.driver.pauseDiscovery()
        self.mode = "guest"
        return connection

    async def _prompt(self, endpoint, code):
        async with self.prompt:
            # Release stale dialogs when a second connection fails while queued.
            if endpoint not in self.questions:
                return
            try:
                answer = await asyncio.wait_for(self.verify(code), 25)
            except TimeoutError:
                answer = False
            if endpoint in self.questions:
                self.driver.confirm(endpoint, bool(answer))

    async def _stream(self, endpoint):
        async def send(data):
            self.transfer_id = self.transfer_id % (2**31 - 1) + 1
            transfer = self.transfer_id
            result = asyncio.get_running_loop().create_future()
            self.transfers[transfer] = (endpoint, result)
            try:
                self.driver.send(endpoint, transfer, data)
                await result
            finally:
                self.transfers.pop(transfer, None)

        def ended():
            if self.streams.get(endpoint) is stream:
                self.streams.pop(endpoint)
                self.driver.disconnect(endpoint)

        stream, connection = await protocol_stream(send, ended, socket_mode=self.socket_mode, limit=self.limit)
        self.streams[endpoint] = stream
        if self.host:
            self.host(*connection)
        elif endpoint == self.endpoint and self.joined and not self.joined.done():
            self.joined.set_result(connection)
        else:
            connection[-1].close()

    async def _poll(self):
        try:
            while True:
                for _ in range(128):
                    event = self.driver.event()
                    if not event:
                        break
                    kind, endpoint, value, data = event
                    if kind in ("found", "lost", "started"):
                        self._discovery_event(kind, endpoint, value)
                    elif kind == "verify":
                        if (self.host or endpoint == self.endpoint) and re.fullmatch(r"[A-Z0-9_-]{5}", value):
                            if endpoint not in self.questions:
                                self.questions.add(endpoint)
                                task = asyncio.create_task(self._prompt(endpoint, value))
                                self.prompt_tasks.add(task)
                                task.add_done_callback(self.prompt_tasks.discard)
                        else:
                            self.driver.confirm(endpoint, False)
                    elif kind == "ready":
                        self.questions.discard(endpoint)
                        if endpoint not in self.streams:
                            await self._stream(endpoint)
                    elif kind == "bytes" and endpoint in self.streams:
                        try:
                            await self.streams[endpoint].receive(data)
                        except ValueError:
                            self.driver.disconnect(endpoint)
                    elif kind in ("sent", "send_failed"):
                        sender, result = self.transfers.get(int(value), (None, None))
                        if result is not None and sender == endpoint and not result.done():
                            if kind == "sent":
                                result.set_result(None)
                            else:
                                result.set_exception(ConnectionError("Nearby could not deliver the data."))
                    elif kind in ("closed", "failed"):
                        self._peer_closed(endpoint, value)
                    elif kind == "error":
                        self.message = value
                        for peer in tuple(self.streams):
                            self._peer_closed(peer, value)
                        for future in (self.started, self.joined):
                            if future and not future.done():
                                future.set_exception(ValueError(value))
                        self.discovery_update.set()
                        self.changed()
                        return
                await asyncio.sleep(0.025)
        finally:
            self.discovery_update.set()

    def _discovery_event(self, kind, endpoint, value):
        if kind == "started" and self.started and not self.started.done():
            self.started.set_result(None)
        if self.mode != "browse":
            return
        if kind == "lost":
            self.found.pop(endpoint, None)
        elif kind == "found" and (match := re.fullmatch(r"([0-9a-f]{16}) (.{1,64})", value)):
            self.found[endpoint] = match.groups()
        self.message = f"Choose a nearby {self.room_name}" if self.found else self.searching
        self.discovery_update.set()
        self.changed()

    def _peer_closed(self, endpoint, reason):
        self.questions.discard(endpoint)
        stream = self.streams.pop(endpoint, None)
        if stream:
            stream.remote_closed()
        if endpoint == self.endpoint and self.joined and not self.joined.done():
            self.joined.set_exception(ValueError(reason or "That nearby device disconnected."))

    async def close(self):
        if self.streams:
            # Let final lobby messages and their transport receipts finish.
            await asyncio.wait([stream.pump for stream in self.streams.values()], timeout=5)
        self.stop()

    def stop(self):
        for future in (self.started, self.joined):
            if future and not future.done():
                future.cancel()
        if self.mode:
            self.driver.stop()
        if self.poller:
            self.poller.cancel()
            self.poller = None
        for stream in self.streams.values():
            stream.abort()
        self.streams.clear()
        for task in self.prompt_tasks:
            task.cancel()
        self.prompt_tasks = set()
        self.questions.clear()
        self.mode = self.host = self.endpoint = self.room = None
        self.started = self.joined = None
        self.found.clear()
        self.discovery_update.set()
