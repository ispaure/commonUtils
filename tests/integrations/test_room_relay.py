"""Hosts and guests meet through the self-hosted relay over two real TLS layers."""

# ----------------------------------------------------------------------------------------------------------------------
# AUTHORSHIP INFORMATION - THIS FILE BELONGS TO MARC-ANDRE VOYER HELPER FUNCTIONS CODEBASE

__author__ = 'Marc-André Voyer'
__copyright__ = 'Copyright (C) 2020-2026, Marc-André Voyer'
__license__ = "MIT License"
__maintainer__ = 'Marc-André Voyer'
__email__ = 'marcandre.voyer@gmail.com'
__status__ = 'Production'

# ----------------------------------------------------------------------------------------------------------------------

from commonUtils.testing.stages import TestStage

TEST_STAGE = TestStage.REGRESSION
import asyncio
from dataclasses import replace
from pathlib import Path
import secrets
import shutil
import ssl
import subprocess
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from commonUtils.integrations.rooms.identity import RoomIdentity, create_identity, native_key, openssl_identity
from commonUtils.integrations.rooms.relay import RelayEndpoint, RelayInvite, RelayRoom, connect_online
from commonUtils.integrations.rooms.relay_server import HEADER_LIMIT, Relay


class RecordingRelay(Relay):
    def __init__(self, **options):
        super().__init__(**options)
        self.forwarded = bytearray()
        self.tamper = False

    async def _copy(self, reader, writer):
        while data := await reader.read(16384):
            self.forwarded.extend(data)
            if self.tamper:
                self.tamper = False
                data = data[:-1] + bytes([data[-1] ^ 1])
            writer.write(data)
            await writer.drain()


class IdentityTests(unittest.TestCase):
    def test_the_interpreter_openssl_identity_serves_tls_13(self):
        identity = create_identity(name="Demo room")
        self.assertIsInstance(identity, RoomIdentity)
        self.assertEqual(len(identity.fingerprint), 32)
        self.assertEqual(identity.context.minimum_version, ssl.TLSVersion.TLSv1_3)
        self.assertTrue(ssl.DER_cert_to_PEM_cert(identity.certificate).startswith("-----BEGIN CERTIFICATE-----"))
        self.assertNotEqual(openssl_identity().certificate, identity.certificate)

    @unittest.skipUnless(sys.platform.startswith("linux"), "Only Linux falls back to the system OpenSSL 3.")
    def test_a_statically_linked_ssl_module_uses_the_system_openssl(self):
        # python-build-standalone links _ssl into the interpreter, with no library to load.
        import _ssl

        with patch.object(_ssl.__spec__, "origin", "built-in"):
            self.assertIsInstance(openssl_identity(name="Demo room"), RoomIdentity)

    def test_android_without_the_native_driver_falls_back_to_openssl(self):
        # Chaquopy raises the Java error for a class the app did not compile in.
        class NoClassDefFoundError(Exception):
            pass

        def jclass(name):
            raise NoClassDefFoundError(f"java.lang.NoClassDefFoundError: {name}")

        with patch.dict(sys.modules, java=SimpleNamespace(jclass=jclass)):
            self.assertIsNone(native_key("android"))
            self.assertIsInstance(create_identity("android"), RoomIdentity)

        def broken(name):
            raise RuntimeError("java.lang.SecurityException: keystore unavailable")

        with patch.dict(sys.modules, java=SimpleNamespace(jclass=broken)), self.assertRaises(RuntimeError):
            native_key("android")

    @unittest.skipUnless(shutil.which("openssl"), "Certifying an external key needs the OpenSSL CLI.")
    def test_an_external_p256_key_is_certified_like_the_native_providers(self):
        with TemporaryDirectory() as folder:
            identity = external_identity(Path(folder), "host")
        subject = subprocess.run(["openssl", "x509", "-inform", "DER", "-noout", "-subject", "-ext",
                                  "extendedKeyUsage"], input=identity.certificate, capture_output=True, check=True)
        self.assertIn(b"Demo room", subject.stdout)
        self.assertIn(b"TLS Web Server Authentication", subject.stdout)


def external_identity(folder, name):
    key = folder / f"{name}.pem"
    subprocess.run(["openssl", "genpkey", "-algorithm", "EC", "-pkeyopt", "ec_paramgen_curve:prime256v1",
                    "-out", key], check=True, capture_output=True)
    public = subprocess.check_output(["openssl", "pkey", "-in", key, "-pubout", "-outform", "DER"])

    def sign(blob):
        return subprocess.check_output(["openssl", "dgst", "-sha256", "-sign", key], input=blob)

    return RoomIdentity.from_key(key.read_bytes(), public, sign, name="Demo room")


@unittest.skipUnless(shutil.which("openssl"), "The relay TLS test needs the OpenSSL CLI.")
class RelayRoomTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        key, certificate = self.root / "relay.key", self.root / "relay.pem"
        subprocess.run(["openssl", "req", "-x509", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:prime256v1",
                        "-nodes", "-subj", "/CN=localhost", "-days", "1", "-addext", "subjectAltName=DNS:localhost",
                        "-keyout", key, "-out", certificate], check=True, capture_output=True)
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(certificate, key)
        self.tap = RecordingRelay(max_guests=2)
        server = await asyncio.start_server(self.tap.serve, "127.0.0.1", 0, ssl=context, limit=HEADER_LIMIT)
        self.addAsyncCleanup(server.wait_closed)
        self.addCleanup(server.close)
        trust = ssl.create_default_context(cafile=certificate)
        self.relay = RelayEndpoint("localhost", server.sockets[0].getsockname()[1], trust)

    async def open_room(self, *, secret_size=16, socket_mode=False):
        identity = external_identity(self.root, f"host-{secrets.token_hex(4)}")
        invite = RelayInvite.issue(identity.certificate, secret_size=secret_size)
        self.lost = asyncio.Event()
        self.guests = []

        async def lost():
            self.lost.set()

        def accept(*connection):
            self.guests.append(connection)
            if not socket_mode:
                reader, writer = connection
                self.echoes.add(asyncio.create_task(self.echo(reader, writer)))

        self.echoes = set()
        room = RelayRoom(self.relay, identity.context, invite, accept, lost, max_links=2, socket_mode=socket_mode)
        self.addAsyncCleanup(room.close)
        await room.start()
        return room

    async def echo(self, reader, writer):
        while line := await reader.readline():
            writer.write(b"echo " + line)
            await writer.drain()
        writer.close()

    async def test_v3_invite_carries_private_bytes_end_to_end(self):
        room = await self.open_room()
        invite = RelayInvite.from_token(room.invite.token)
        self.assertEqual((len(invite.secret), len(invite.certificate_pin)), (16, 16))
        reader, writer = await connect_online(self.relay, invite)
        marker = b"private marker " + secrets.token_hex(8).encode()
        writer.write(marker + b"\n")
        await writer.drain()
        self.assertEqual(await asyncio.wait_for(reader.readline(), 5), b"echo " + marker + b"\n")
        self.assertNotIn(marker, self.tap.forwarded)
        self.assertNotIn(invite.secret, self.tap.forwarded)
        writer.close()

    async def test_v2_invites_from_earlier_hosts_still_join(self):
        room = await self.open_room(secret_size=32)
        invite = RelayInvite.from_token(room.invite.token)
        self.assertEqual(len(room.invite.token), 107)
        reader, writer = await connect_online(self.relay, invite)
        writer.write(b"hello\n")
        await writer.drain()
        self.assertEqual(await asyncio.wait_for(reader.readline(), 5), b"echo hello\n")
        writer.close()

    async def test_wrong_secret_or_pin_never_reaches_the_host(self):
        room = await self.open_room()
        invite = RelayInvite.from_token(room.invite.token)
        with self.assertRaisesRegex(ValueError, "private connection. Ask for a fresh Demo invite"):
            await connect_online(self.relay, replace(invite, secret=secrets.token_bytes(16)), app="Demo")
        with self.assertRaisesRegex(ValueError, "online lobby identity does not match"):
            await connect_online(self.relay, replace(invite, fingerprint=secrets.token_bytes(16)), noun="lobby")
        self.assertEqual(self.guests, [])

    async def test_socket_mode_hands_the_host_a_blocking_socket(self):
        room = await self.open_room(socket_mode=True)
        connection, = await connect_online(self.relay, RelayInvite.from_token(room.invite.token), socket_mode=True)
        for _ in range(50):
            if self.guests:
                break
            await asyncio.sleep(0.05)
        (host_socket,), = self.guests
        connection.setblocking(True)
        host_socket.setblocking(True)
        await asyncio.to_thread(connection.sendall, b"ping")
        self.assertEqual(await asyncio.to_thread(host_socket.recv, 4), b"ping")
        connection.close()
        host_socket.close()

    async def test_tampered_ciphertext_ends_the_link(self):
        room = await self.open_room()
        reader, writer = await connect_online(self.relay, RelayInvite.from_token(room.invite.token))
        self.tap.tamper = True
        writer.write(b"vault\n")
        await writer.drain()
        self.assertEqual(await asyncio.wait_for(reader.readline(), 5), b"")
        writer.close()

    async def test_a_client_context_made_elsewhere_does_not_end_a_live_link(self):
        room = await self.open_room()
        reader, writer = await connect_online(self.relay, RelayInvite.from_token(room.invite.token))
        # OpenSSL 3.0 leaves an error on the thread's queue when it makes a client context.
        ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        await asyncio.sleep(0.2)
        writer.write(b"still here\n")
        await writer.drain()
        self.assertEqual(await asyncio.wait_for(reader.readline(), 5), b"echo still here\n")
        writer.close()

    async def test_relay_capacity_and_host_loss(self):
        room = await self.open_room()
        invite = RelayInvite.from_token(room.invite.token)
        links = [await connect_online(self.relay, invite) for _ in range(2)]
        with self.assertRaises(ValueError):
            await connect_online(self.relay, invite)
        for _, writer in links:
            writer.close()
        await room.close()
        self.assertFalse(self.lost.is_set(), "closing the room on purpose is not a loss")


if __name__ == "__main__":
    unittest.main()
