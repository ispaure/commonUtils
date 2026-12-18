"""Invite activation, generated-project patches and the configurable Cloudflare relay Worker."""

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
import json
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from commonUtils.integrations.rooms import activation
from commonUtils.integrations.rooms.native_build import (android_invite_launcher, android_invite_manifest,
                                                         apple_invite_launcher, install_android_room_drivers)

ROOMS = Path(__file__).resolve().parents[2] / "integrations" / "rooms"
WORKER = ROOMS / "cloudflare" / "worker.js"
JSC = Path("/System/Library/Frameworks/JavaScriptCore.framework/Versions/Current/Helpers/jsc")
MANIFEST = '''<manifest>
    <application>
        <activity android:name="org.beeware.android.MainActivity" />
    </application>
</manifest>'''
LAUNCHER = '''public class MainActivity {
    protected void onCreate(Bundle state) {
        userCode("onCreate");
    }

    public void setContentView(View view, ViewGroup.LayoutParams lp) {
    }
}'''


class ActivationTests(unittest.TestCase):
    def setUp(self):
        self.addCleanup(activation.listen, None)
        self.addCleanup(setattr, activation, "_pending", None)

    def test_a_cold_launch_url_waits_for_the_handler(self):
        calls = []

        class Loop:
            def call_soon_threadsafe(self, callback, *args):
                callback(*args)

        with patch.object(activation, "_loop", return_value=None):
            activation.receive_url("demo://invite/#early")
        with patch.object(activation, "_loop", return_value=Loop()):
            activation.listen(calls.append)
            activation.receive_url("demo://invite/#late")
        self.assertEqual(calls, ["demo://invite/#early", "demo://invite/#late"])
        activation.listen(None)
        activation.receive_url("demo://invite/#later")
        self.assertEqual(activation._pending, "demo://invite/#later")


class GeneratedProjectTests(unittest.TestCase):
    def test_android_invites_register_the_scheme_and_verified_page(self):
        xml = android_invite_manifest(MANIFEST, "demo", ("relay.example", "/j"))
        self.assertIn('android:name="io.github.ispaure.commonutils.InviteActivity"', xml)
        self.assertIn('<data android:scheme="demo" android:host="invite" android:path="/" />', xml)
        self.assertIn('<data android:scheme="https" android:host="relay.example" android:path="/j" />', xml)
        self.assertNotIn("autoVerify", android_invite_manifest(MANIFEST, "demo"))
        # An app's earlier manifest patch can leave </application> unindented.
        patched = MANIFEST.replace("    </application>", '    <service android:name="Music" />\n</application>')
        self.assertRegex(android_invite_manifest(patched, "demo"),
                         r'<service android:name="Music" />\n        <activity\n(.*\n)*        </activity>\n</application>')
        java = android_invite_launcher(LAUNCHER)
        self.assertEqual(java.count("io.github.ispaure.commonutils.InviteActivity.deliver("), 2)
        self.assertIn("protected void onNewIntent(android.content.Intent intent)", java)
        with self.assertRaises(ValueError):
            android_invite_launcher(java.replace('userCode("onCreate");', ""))
        with self.assertRaises(ValueError):
            android_invite_manifest(MANIFEST + MANIFEST, "demo")

    def test_apple_launcher_uses_the_shared_delegate(self):
        source = 'UIApplicationMain(argc, argv, nil, @"PythonAppDelegate");'
        self.assertEqual(apple_invite_launcher(source), 'UIApplicationMain(argc, argv, nil, @"CUInviteAppDelegate");')
        with self.assertRaises(ValueError):
            apple_invite_launcher(source * 2)

    def test_apps_copy_only_the_drivers_they_use(self):
        with TemporaryDirectory() as folder:
            install_android_room_drivers(Path(folder), ("camera", "identity", "invites"))
            package = Path(folder) / "io/github/ispaure/commonutils"
            self.assertEqual(sorted(path.name for path in package.iterdir()),
                             ["InviteActivity.java", "RoomIdentity.java", "RoomViewfinder.java"])
            with self.assertRaises(ValueError):
                install_android_room_drivers(Path(folder), ("bluetooth",))

    def test_native_sources_carry_no_app_identity(self):
        for path in [*ROOMS.joinpath("native").rglob("*.*"), *ROOMS.parents[1].joinpath(
                "ui/native/rooms/native").rglob("*.*"), WORKER]:
            if path.suffix in (".swift", ".m", ".java", ".js"):
                with self.subTest(path=path.name):
                    text = path.read_text(encoding="utf-8").replace('"CATCADE1"', "")
                    self.assertIsNone(re.search(r"catcade|yasashii|workers\.dev", text, re.I))


@unittest.skipUnless(JSC.is_file(), "The Worker page checks use the system JavaScriptCore shell.")
class WorkerPageTests(unittest.TestCase):
    def run_worker(self, script):
        source = WORKER.read_text(encoding="utf-8")
        source = source.replace('import { DurableObject } from "cloudflare:workers"', "class DurableObject {}")
        source = source.replace("export default {", "const worker = {").replace("export class", "class")
        stubs = "class TextEncoder { encode(s) { return s } }; class TextDecoder { decode(s) { return s } };\n"
        with TemporaryDirectory() as folder:
            path = Path(folder) / "worker.js"
            path.write_text(stubs + source + "\n" + script, encoding="utf-8")
            result = subprocess.run([JSC, path], capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        return result.stdout

    def test_invite_pages_and_android_links_come_from_configuration(self):
        env = {
            "INVITE_PAGES": [
                {"path": "/j", "scheme": "demo", "app": "Demo", "title": "Join a <Demo> lobby",
                 "colors": {"background": "#fff7fc", "headingFont": "x}</style><script>"}},
                {"path": "bad", "scheme": "demo", "app": "Broken"},
                {"path": "/k", "scheme": "Not A Scheme", "app": "Broken"},
            ],
            "ANDROID_APPS": json.dumps([{"package": "com.example.demo", "fingerprints": ["AA:BB"]}]),
        }
        output = self.run_worker(f'''
const env = {json.dumps(env)}
const pages = invitePages(env)
print(JSON.stringify([...pages.keys()]))
const page = pages.get("/j")
print(JSON.stringify(page.colors))
print(invitePage(page))
print("@@SCRIPT@@")
print(openInvite(page))
print("@@LINKS@@")
print(androidLinks(env))
print(androidLinks({{}}))
''')
        keys, colors, rest = output.split("\n", 2)
        self.assertEqual(json.loads(keys), ["/j"])
        self.assertEqual(json.loads(colors)["background"], "#fff7fc")
        self.assertEqual(json.loads(colors)["headingFont"], "Georgia,serif", "unsafe CSS falls back")
        page, rest = rest.split("@@SCRIPT@@")
        script, links = rest.split("@@LINKS@@")
        self.assertIn("<title>Join a &#60;Demo&#62; lobby</title>", page)
        self.assertIn('<script defer src="/j.js"></script>', page)
        self.assertIn("Open Demo", page)
        self.assertNotIn("<script>", page.replace('<script defer src="/j.js"></script>', ""))
        self.assertIn('const scheme = "demo"', script)
        self.assertIn('scheme + "://invite/#" + token', script)
        configured, empty = links.strip().splitlines()
        self.assertEqual(json.loads(configured)[0]["target"]["package_name"], "com.example.demo")
        self.assertEqual(json.loads(empty), [])

    def test_page_script_recognizes_every_token_form(self):
        tagged = "l" + "ZGVtbzovL2pvaW4vMTkyLjE2OC4xLjQ6NDI0Mg"  # demo://join/192.168.1.4:4242
        plain = "ZGVtbzovL2pvaW4vMTkyLjE2OC4xLjQ6NDI0Mg"
        online = "o" + "A" * 64
        output = self.run_worker(f'''
const page = invitePages({{INVITE_PAGES: [{{path: "/j", scheme: "demo", app: "Demo"}}]}}).get("/j")
const elements = {{}}
const document = {{ getElementById: id => elements[id] ??= {{ hidden: true }} }}
for (const token of {json.dumps([tagged, plain, online, "short", "o" + "A" * 63])}) {{
  for (const key of Object.keys(elements)) delete elements[key]
  const location = {{ hash: "#" + token }}
  const atob = text => {{ const b = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/"
    let bits = "", out = ""; for (const c of text.replace(/=+$/, "")) bits += b.indexOf(c).toString(2).padStart(6, "0")
    for (let i = 0; i + 8 <= bits.length; i += 8) out += String.fromCharCode(parseInt(bits.slice(i, i + 8), 2))
    return out }}
  new Function("location", "document", "atob", openInvite(page))(location, document, atob)
  print(JSON.stringify([elements.open?.href ?? "", elements.local?.hidden ?? true, elements.invalid?.hidden ?? true]))
}}
''')
        rows = [json.loads(line) for line in output.strip().splitlines()]
        self.assertEqual(rows[0], ["demo://invite/#" + tagged, False, True])
        self.assertEqual(rows[1], ["demo://invite/#" + plain, False, True])
        self.assertEqual(rows[2], ["demo://invite/#" + online, True, True])
        self.assertEqual(rows[3][2], False, "a malformed token shows the invalid notice")
        self.assertEqual(rows[4][0], "demo://invite/#o" + "A" * 63, "an untagged-looking token still opens the app")


if __name__ == "__main__":
    unittest.main()
