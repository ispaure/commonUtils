"""Local room addresses, hotspot preference, DNS-SD browse state and per-app online settings."""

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
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

from commonUtils.integrations.rooms.config import (RoomSettings, build_room_settings, invite_page, load_room_settings,
                                                   write_room_settings)
from commonUtils.integrations.rooms.discovery import (Advertisement, DiscoveryText, FoundRoom, LanDiscovery,
                                                      service_type)
from commonUtils.integrations.rooms.network import (AddressError, discovered_address, host_address, private_endpoint,
                                                    suggested_address)


class AddressTests(unittest.TestCase):
    def test_private_endpoints_only(self):
        self.assertEqual(private_endpoint(" 192.168.1.4 ", "4242"), ("192.168.1.4", 4242))
        self.assertEqual(private_endpoint("10.0.0.2", 0, bind=True), ("10.0.0.2", 0))
        for address, port, code in (("8.8.8.8", 1, "address"), ("fe80::1", 1, "address"), (None, 1, "address"),
                                    ("192.168.1.4", 0, "port"), ("192.168.1.4", "65536", "port"),
                                    ("192.168.1.4", True, "port")):
            with self.subTest(address=address, port=port), self.assertRaises(AddressError) as caught:
                private_endpoint(address, port)
            self.assertEqual(caught.exception.code, code)

    def test_discovery_uses_the_first_joinable_ipv4(self):
        self.assertEqual(discovered_address([None, "bad TXT", "fe80::1", "127.0.0.1", "192.168.1.8"]), "192.168.1.8")
        self.assertEqual(discovered_address(["172.20.10.1", "192.168.1.8"]), "172.20.10.1")
        self.assertIsNone(discovered_address(["8.8.8.8", "127.0.0.1", "::1"]))

    def test_hotspot_address_wins_over_the_cellular_default_route(self):
        self.assertEqual(host_address([("lan", "192.168.1.12"), ("hotspot", "172.20.10.1")], "10.18.45.2"),
                         "172.20.10.1")
        self.assertEqual(host_address([("hotspot", "192.168.43.1")], ""), "192.168.43.1")
        self.assertEqual(host_address([("lan", "10.0.1.4"), ("lan", "192.168.1.12")], "192.168.1.12"),
                         "192.168.1.12")
        self.assertEqual(host_address([("hotspot", "127.0.0.1"), ("hotspot", "8.8.8.8"), (None, "10.0.0.9")],
                                      "10.0.0.4"), "10.0.0.4")

    def test_custom_validators_choose_their_own_addresses(self):
        def public(address, port, bind=False):
            return address, port

        self.assertEqual(discovered_address(["8.8.8.8"], public), "8.8.8.8")
        self.assertEqual(host_address([("lan", "8.8.4.4")], "", public), "8.8.4.4")
        self.assertIsInstance(suggested_address(), str)

    @unittest.skipUnless(sys.platform == "darwin", "Darwin reports interface types through getifaddrs")
    def test_apple_interfaces_reads_this_host(self):
        from commonUtils.integrations.rooms.network import apple_interfaces

        for kind, address in apple_interfaces():
            self.assertIn(kind, ("lan", "hotspot"))
            self.assertEqual(address.count("."), 3)


class FakeDriver:
    def __init__(self):
        self.event = None
        self.published = []
        self.stopped = 0

    def browse(self, event):
        self.event = event

    def stop_browse(self):
        self.stopped += 1

    def publish(self, advertisement):
        self.published.append(advertisement)

    def unpublish(self):
        self.published.append(None)

    @staticmethod
    def host_interfaces():
        return [("lan", "192.168.1.12"), ("hotspot", "172.20.10.1")]


class DiscoveryTests(unittest.IsolatedAsyncioTestCase):
    async def test_browse_validates_updates_removes_and_ignores_stale_callbacks(self):
        changes = []
        driver = FakeDriver()
        discovery = LanDiscovery(driver, lambda: changes.append(discovery.status), text=DiscoveryText("lobby", "lobbies"))
        discovery.browse()
        self.assertEqual(discovery.status, "Looking for lobbies on this network…")
        event = driver.event
        event("a", "Pearl’s\x00 lobby", "192.168.1.8", 49112, {"ip": "192.168.1.8", "pw": "1"})
        event("b", "Public", "8.8.8.8", 1)
        event("c", "Loopback", "127.0.0.1", 1)
        self.assertEqual([room.location for room in discovery.found.values()], ["192.168.1.8:49112"])
        room = discovery.found["a"]
        self.assertEqual((room.name, room.attribute("pw"), room.attribute("ip")), ("Pearl’s lobby", "1", ""))
        self.assertEqual(discovery.status, "Choose a lobby.")
        count = len(changes)
        event("a", "Pearl’s\x00 lobby", "192.168.1.8", 49112, {"pw": "1"})
        self.assertEqual(len(changes), count, "an unchanged advertisement does not repaint")
        event("a")
        self.assertFalse(discovery.found)
        discovery.stop()
        event("late", "Late", "192.168.1.9", 1)
        self.assertFalse(discovery.found)
        self.assertEqual(discovery.host_address("10.0.0.4"), "172.20.10.1")

    async def test_errors_timeouts_and_missing_drivers(self):
        driver = FakeDriver()
        discovery = LanDiscovery(driver, lambda: None, timeout=0.01)
        discovery.browse()
        driver.event(None)
        self.assertEqual(discovery.status, DiscoveryText().unavailable)
        discovery.browse()
        await asyncio.sleep(0.05)
        self.assertEqual(discovery.status, "No rooms found. Join the host’s Wi-Fi or hotspot, then refresh.")
        quiet = LanDiscovery(None, lambda: None)
        quiet.browse()
        self.assertEqual((quiet.searching, quiet.error), (False, ""))
        strict = LanDiscovery(None, lambda: None, missing_is_error=True)
        strict.browse()
        self.assertEqual(strict.status, DiscoveryText().unavailable)
        self.assertEqual(quiet.host_address("10.0.0.4"), "10.0.0.4")
        quiet.stop()
        strict.stop()

    async def test_publish_puts_the_address_and_attributes_in_txt(self):
        driver = FakeDriver()
        discovery = LanDiscovery(driver, lambda: None)
        discovery.publish("Host’s room", "192.168.1.8", 4242, {"pin": "ab", "pw": "0"})
        discovery.publish("Bad", "8.8.8.8", 4242)
        discovery.unpublish()
        advertisement, stop = driver.published
        self.assertEqual(advertisement, Advertisement("Host’s room", "192.168.1.8", 4242, {"pin": "ab", "pw": "0"}))
        self.assertEqual(advertisement.record, {"ip": "192.168.1.8", "pin": "ab", "pw": "0"})
        self.assertIsNone(stop)

    async def test_loopback_rooms_are_kept_only_when_asked(self):
        driver = FakeDriver()
        strict = LanDiscovery(driver, lambda: None)
        strict.publish("Test room", "127.0.0.1", 4242)
        self.assertEqual(driver.published, [])
        strict.browse()
        driver.event("a", "A", "127.0.0.1", 1)
        self.assertEqual(strict.found, {})
        strict.stop()
        relaxed = LanDiscovery(driver, lambda: None, loopback=True)
        relaxed.publish("Test room", "127.0.0.1", 4242)
        self.assertEqual(driver.published, [Advertisement("Test room", "127.0.0.1", 4242, {})])
        relaxed.browse()
        driver.event("a", "A", "127.0.0.1", 1)
        self.assertEqual(relaxed.found["a"].location, "127.0.0.1:1")
        relaxed.stop()

    async def test_apps_can_map_advertisements_to_their_own_values(self):
        driver = FakeDriver()

        def found(name, address, port, attributes):
            if attributes.get("pin") != "ok":
                raise ValueError
            return FoundRoom.checked(name, address, port, attributes)

        discovery = LanDiscovery(driver, lambda: None, found=found)
        discovery.browse()
        driver.event("a", "A", "192.168.1.8", 1, {"pin": "no"})
        driver.event("b", "B", "192.168.1.9", 1, {"pin": "ok"})
        self.assertEqual(list(discovery.found), ["b"])
        discovery.stop()

    def test_service_types(self):
        self.assertEqual(service_type("_example._tcp"), "_example._tcp")
        for invalid in ("example", "_Example._tcp", "_a-._tcp", "_toolongservicename._tcp"):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                service_type(invalid)


class RoomSettingsTests(unittest.TestCase):
    def test_settings_validate_and_describe_the_android_route(self):
        settings = RoomSettings("wss://relay.example", "https://relay.example/j")
        self.assertEqual((settings.relay.hostname, settings.relay.websocket), ("relay.example", True))
        self.assertEqual(settings.invite_prefix, "https://relay.example/j#")
        self.assertEqual(settings.invite_route, ("relay.example", "/j"))
        self.assertIsNone(RoomSettings().relay)
        self.assertIsNone(RoomSettings().invite_route)
        for invalid in ("http://relay.example/j", "https://relay.example/", "https://relay.example/j?x=1",
                        "https://user@relay.example/j", ""):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                invite_page(invalid)
        with self.assertRaises(ValueError):
            RoomSettings("ws://insecure.example")

    def test_project_values_environment_overrides_and_build_output(self):
        values = {"online.relay_address": "wss://relay.example", "online.invite_web": "https://relay.example/j",
                  "firebase.group": "friends"}
        environ = {"DEMO_ONLINE_RELAY": "relay.other:8443"}
        settings = build_room_settings(values, relay_variable="DEMO_ONLINE_RELAY", web_variable="DEMO_INVITE_WEB",
                                       environ=environ)
        self.assertEqual(settings, RoomSettings("relay.other:8443", "https://relay.example/j"))
        declared = {"online.relay_address": {"value": "wss://relay.example", "label": "Relay"}}
        self.assertEqual(RoomSettings.from_project(declared), RoomSettings("wss://relay.example"))
        with TemporaryDirectory() as folder:
            path = write_room_settings(folder, settings)
            self.assertEqual(json.loads(path.read_text()), {"address": "relay.other:8443",
                                                            "invite_web": "https://relay.example/j"})
            self.assertEqual(RoomSettings.from_json(path.read_text()), settings)

    def test_packages_read_the_built_file_then_the_checkout_defaults(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            package = root / "src" / "roomdemo_pkg"
            package.mkdir(parents=True)
            (package / "__init__.py").write_text("")
            (root / "build-project.json").write_text(json.dumps({"settings": {
                "online.relay_address": {"value": "wss://relay.example"},
                "online.invite_web": {"value": "https://relay.example/j"}}}))
            sys.path.insert(0, str(root / "src"))
            self.addCleanup(sys.path.remove, str(root / "src"))
            self.assertEqual(load_room_settings("roomdemo_pkg", environ={}),
                             RoomSettings("wss://relay.example", "https://relay.example/j"))
            self.assertEqual(load_room_settings("roomdemo_pkg", relay_variable="DEMO_ONLINE_RELAY",
                                                environ={"DEMO_ONLINE_RELAY": "relay.other"}).relay_address,
                             "relay.other")
            write_room_settings(package, RoomSettings("wss://built.example"))
            self.assertEqual(load_room_settings("roomdemo_pkg", environ={}), RoomSettings("wss://built.example"))


if __name__ == "__main__":
    unittest.main()
