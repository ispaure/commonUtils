"""Room invite links, relay tokens and the persisted forms that earlier app builds issued."""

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
import base64
from dataclasses import replace
import secrets
import unittest

from commonUtils.integrations.rooms.invites import (InviteLinks, InviteText, LanInvite, NearbyInvite, RoomInvites,
                                                    decode_link, encode_link)
from commonUtils.integrations.rooms.relay import TOKEN_SIZES, RelayInvite


WEB = "https://relay.example/j"
KEY = "A" * 43


def certificate():
    return secrets.token_bytes(300)


class RelayTokenTests(unittest.TestCase):
    def test_compact_tokens_carry_room_secret_and_pin(self):
        invite = RelayInvite.issue(certificate())
        self.assertEqual((len(invite.room), len(invite.secret), len(invite.certificate_pin)), (32, 16, 16))
        self.assertEqual(len(invite.token), 64)
        parsed = RelayInvite.from_token(invite.token)
        self.assertEqual((parsed.room, parsed.secret, parsed.certificate_pin),
                         (invite.room, invite.secret, invite.certificate_pin))
        self.assertTrue(parsed.pins(invite.certificate))
        self.assertFalse(parsed.pins(certificate()))
        self.assertNotIn(invite.secret.hex(), repr(invite))

    def test_earlier_full_size_tokens_still_parse(self):
        # Yasashii hosts and earlier Catcade hosts issued 256-bit secrets with full SHA-256 pins.
        legacy = RelayInvite(secrets.token_hex(16).encode(), b"", secrets.token_bytes(32), secrets.token_bytes(32))
        self.assertEqual(len(legacy.token), 107)
        self.assertEqual(RelayInvite.from_token(legacy.token), legacy)
        self.assertEqual(set(TOKEN_SIZES), {64, 107})
        for invalid in (legacy.token[:-1], legacy.token[:64] + "!", "", None, "A" * 65):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                RelayInvite.from_token(invalid)


class InviteLinkTests(unittest.TestCase):
    def test_tagged_wrapping_round_trips_and_rejects_other_hosts(self):
        links = InviteLinks("demo", WEB)
        native = "demo://join/192.168.1.4:4242"
        shared = links.wrap(native)
        self.assertEqual(shared, f"{WEB}#l{encode_link(native)}")
        self.assertEqual(links.unwrap(shared), ("link", native))
        self.assertEqual(links.activated("demo://invite/#" + shared.split("#", 1)[1]), ("link", native))
        token = RelayInvite.issue(certificate()).token
        self.assertEqual(links.unwrap(links.wrap("demo://online/v3/" + token, online_token=token)), ("online", token))
        for invalid in (shared.replace("relay.example", "example.com"), "demo://join/192.168.1.4:4242",
                        f"{WEB}#l" + encode_link("other://join/1.2.3.4:5"), f"{WEB}#lYQ"):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                links.activated(invalid)

    def test_untagged_tokens_from_earlier_builds_are_accepted(self):
        native = "demo://join#1/192.168.1.24:51320/" + "a" * 64 + "/" + "b" * 64
        plain = InviteLinks("demo", WEB, tagged=False)
        shared = plain.wrap(native)
        self.assertEqual(shared, f"{WEB}#{encode_link(native)}")
        self.assertEqual(InviteLinks("demo", WEB).unwrap(shared), ("link", native))
        self.assertEqual(plain.unwrap(f"{WEB}#l{encode_link(native)}"), ("link", native))

    def test_without_a_web_page_the_native_link_is_shared(self):
        links = InviteLinks("demo")
        self.assertEqual(links.wrap("demo://nearby/0011223344556677"), "demo://nearby/0011223344556677")
        self.assertEqual(links.prefixes, ("demo://",))

    def test_find_takes_exactly_one_invite_from_pasted_text(self):
        links = InviteLinks("demo", WEB)
        self.assertEqual(links.find("Join me\ndemo://nearby/0011223344556677 now"), "demo://nearby/0011223344556677")
        self.assertIsNone(links.find("192.168.1.4:4242"))
        for invalid in ("demo://a demo://b", "x" * 3000, None):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                links.find(invalid)
        with self.assertRaises(ValueError):
            links.find("demo://a\n", scanned=True)

    def test_tokens_must_be_canonical_base64(self):
        self.assertEqual(decode_link(encode_link("demo://x")), "demo://x")
        for invalid in (encode_link("demo://x") + "=", "AAAA====", "a b", ""):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                decode_link(invalid)
        with self.assertRaises(ValueError):
            InviteLinks("Bad Scheme")


class StandardGrammarTests(unittest.TestCase):
    def setUp(self):
        self.invites = RoomInvites("demo", WEB, text=InviteText("Demo", "lobby"))

    def test_local_nearby_and_online_invites_share_scan_and_activate(self):
        online = RelayInvite.issue(certificate())
        for invite in (LanInvite("192.168.4.13", 4242, KEY), NearbyInvite("a1b2c3d4e5f60011", KEY),
                       LanInvite("172.20.10.1", 49120)):
            with self.subTest(invite=invite):
                shared = self.invites.share(invite)
                self.assertTrue(shared.startswith(WEB + "#"))
                self.assertEqual(self.invites.parse(shared, invite_only=True), invite)
                self.assertEqual(self.invites.parse(self.invites.link(invite), scanned=True), invite)
                self.assertEqual(self.invites.activated(shared), invite)
                self.assertEqual(self.invites.activated("demo://invite/#" + shared.split("#", 1)[1]), invite)
        code = self.invites.scan_code(online)
        self.assertTrue(code.startswith("demo://online/v3/"))
        parsed = self.invites.parse(code, scanned=True)
        self.assertEqual((parsed.room, parsed.secret, parsed.certificate_pin),
                         (online.room, online.secret, online.certificate_pin))
        self.assertEqual(self.invites.parse("Join my game\n" + self.invites.share(online), invite_only=True), parsed)

    def test_v2_and_full_certificate_online_links_still_parse(self):
        legacy = replace(RelayInvite.issue(certificate()), secret=secrets.token_bytes(32))
        full = self.invites.link(legacy)
        self.assertTrue(full.startswith("demo://online/" + legacy.room.decode() + "#"))
        self.assertEqual(self.invites.parse_online(full), legacy)
        compact = self.invites.scan_code(legacy)
        self.assertTrue(compact.startswith("demo://online/v2/"))
        self.assertEqual(self.invites.parse(compact, scanned=True).certificate_pin, legacy.certificate_pin)
        with self.assertRaisesRegex(ValueError, "full Demo online"):
            self.invites.parse_online("demo://online/v2/" + RelayInvite.issue(certificate()).token)
        for raw in ("demo://join/192.168.0.1:1234", "demo://online/short#abcd", "x" * 1401):
            with self.subTest(raw=raw[:40]), self.assertRaisesRegex(ValueError, "full Demo"):
                self.invites.parse_online(raw)

    def test_addresses_and_scanned_endpoints(self):
        self.assertEqual(self.invites.address_link("192.168.4.13", 4242), "demo://join/192.168.4.13:4242")
        for value in ("demo://join/192.168.4.13:4242", "192.168.4.13:4242", "Join me\n192.168.4.13:4242"):
            self.assertEqual(self.invites.address_endpoint(value), ("192.168.4.13", 4242))
            self.assertEqual(self.invites.parse(value), LanInvite("192.168.4.13", 4242))
        for invalid in ("1.2.3.4:4242", "192.168.1.1:0", "192.168.1.1", "192.168.1.1:4242\n192.168.1.2:4242"):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                self.invites.address_endpoint(invalid)
        for invalid in ("https://example.com", "192.168.4.13:4242", "demo://join/8.8.8.8:4242",
                        "demo://join/192.168.4.13:0", "demo://join/192.168.4.13:4242\n"):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                self.invites.scanned_endpoint(invalid)

    def test_malformed_keys_rooms_and_wrappers_are_rejected(self):
        shared = self.invites.share(RelayInvite.issue(certificate()))
        for invalid in ("demo://join/192.168.4.13:4242#short", "demo://nearby/XYZ", shared[:-1],
                        shared.replace("/j#", "/j?token="), WEB + "#lYQ"):
            with self.subTest(invalid=invalid), self.assertRaisesRegex(ValueError, "Demo"):
                self.invites.parse(invalid, invite_only=True)
        with self.assertRaisesRegex(ValueError, "full Demo invitation"):
            self.invites.activated("demo://join/192.168.4.13:4242")

    def test_custom_endpoint_policies_are_used(self):
        def any_ipv4(address, port, bind=False):
            return address, int(port)

        open_grammar = RoomInvites("demo", endpoint=any_ipv4)
        self.assertEqual(open_grammar.parse("8.8.8.8:53"), LanInvite("8.8.8.8", 53))
        self.assertEqual(open_grammar.share(LanInvite("8.8.8.8", 53)), "demo://join/8.8.8.8:53")

    def test_untagged_wrapped_legacy_local_link(self):
        native = "demo://join/192.168.4.13:4242#" + KEY
        legacy = WEB + "#" + base64.urlsafe_b64encode(native.encode()).decode().rstrip("=")
        self.assertEqual(self.invites.parse(legacy, invite_only=True), LanInvite("192.168.4.13", 4242, KEY))


if __name__ == "__main__":
    unittest.main()
