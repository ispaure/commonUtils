"""scripts/cu_provisioning.py, cu_app_icon.py, cu_source_revision.py and cu_info_plist.py.

Run from apple/Ports/AppTemplate: python3 -m unittest discover -s tests
"""
import contextlib
from datetime import datetime, timedelta, timezone
import io
import json
import os
from pathlib import Path
import plistlib
import shutil
import struct
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest import mock
import zlib

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import cu_app_icon  # noqa: E402
import cu_info_plist  # noqa: E402
import cu_provisioning  # noqa: E402
import cu_source_revision  # noqa: E402

NOW = datetime(2026, 12, 18, tzinfo=timezone.utc)
BUNDLE = "io.github.example.port-ios"
TEAM = "ABCDE12345"


def profile(app_id=f"{TEAM}.{BUNDLE}", *, uuid="11111111-2222-3333-4444-555555555555", expires=NOW + timedelta(days=30),
            created=NOW - timedelta(days=1), devices=("00008110-001A2B3C4D5E6F70",), containers=None,
            services=None, development=True, platform=("iOS",), extra=None):
    entitlements = {"application-identifier": app_id, "com.apple.developer.team-identifier": TEAM,
                    "get-task-allow": development}
    if containers is not None:
        entitlements["com.apple.developer.icloud-container-identifiers"] = list(containers)
        entitlements["com.apple.developer.icloud-services"] = services if services is not None else "*"
        entitlements["com.apple.developer.icloud-container-environment"] = ["Development", "Production"]
    entitlements.update(extra or {})
    # plistlib reads dates as naive UTC.
    return {"UUID": uuid, "TeamIdentifier": [TEAM], "ApplicationIdentifierPrefix": [TEAM],
            "ExpirationDate": expires.replace(tzinfo=None), "CreationDate": created.replace(tzinfo=None),
            "Platform": list(platform), "ProvisionedDevices": list(devices), "Entitlements": entitlements}


def signed_bytes(data):
    # Shape of a CMS-signed profile: DER framing around the XML property list.
    return b"\x30\x82\x10\x00\x06\x09*\x86H\x86\xf7\r\x01\x07\x02" + plistlib.dumps(data) + b"\xa0\x82\x01\x00tail"


class ProvisioningTests(unittest.TestCase):
    def test_decode_reads_the_embedded_plist_without_security(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "x.mobileprovision"
            path.write_bytes(signed_bytes(profile()))
            self.assertEqual(cu_provisioning.decode_profile(path, use_security=False)["UUID"], profile()["UUID"])
            path.write_bytes(b"garbage")
            with self.assertRaises(cu_provisioning.ProfileError):
                cu_provisioning.decode_profile(path, use_security=False)

    def test_bundle_scope(self):
        scope = cu_provisioning.bundle_scope
        self.assertEqual(scope(f"{TEAM}.{BUNDLE}", BUNDLE, TEAM), "exact")
        self.assertEqual(scope(f"{TEAM}.*", BUNDLE, TEAM), "wildcard")
        self.assertEqual(scope(f"{TEAM}.io.github.example.*", BUNDLE), "wildcard")
        self.assertIsNone(scope(f"{TEAM}.io.github.other.*", BUNDLE))
        self.assertIsNone(scope(f"OTHERTEAM1.{BUNDLE}", BUNDLE, TEAM))
        self.assertIsNone(scope("", BUNDLE))

    def test_a_fitting_profile_has_no_problem(self):
        data = profile(containers=[f"iCloud.{BUNDLE}"])
        self.assertEqual(cu_provisioning.check_profile(
            data, BUNDLE, team=TEAM, containers=[f"iCloud.{BUNDLE}"], devices=["00008110001a2b3c4d5e6f70"],
            development=True, now=NOW), [])

    def test_each_mismatch_is_reported(self):
        data = profile(app_id=f"{TEAM}.*", expires=NOW - timedelta(days=1), devices=(), platform=("tvOS",))
        problems = cu_provisioning.check_profile(data, "other.bundle", team="OTHERTEAM1",
                                                 containers=[f"iCloud.{BUNDLE}"], devices=["00008110-0000000000000000"],
                                                 development=False, now=NOW)
        text = "\n".join(problems)
        for expected in ("expired", "not for iOS", "another team", "does not authorize", "distribution profile",
                         f"iCloud.{BUNDLE}", "is not in the profile"):
            self.assertIn(expected, text)

    def test_cloud_enabled(self):
        container = f"iCloud.{BUNDLE}"
        granted = profile(containers=[container])["Entitlements"]
        self.assertTrue(cu_provisioning.cloud_enabled(granted, container, provisioning=True))
        self.assertFalse(cu_provisioning.cloud_enabled(granted, container))  # signed apps need ["CloudKit"]
        signed = {"com.apple.developer.icloud-container-identifiers": [container],
                  "com.apple.developer.icloud-services": ["CloudKit"]}
        self.assertTrue(cu_provisioning.cloud_enabled(signed, container))
        self.assertFalse(cu_provisioning.cloud_enabled(signed, "iCloud.other"))

    def install(self, home, profiles):
        folder = Path(home) / cu_provisioning.PROFILE_DIRECTORIES[0]
        folder.mkdir(parents=True)
        for data in profiles:
            (folder / f"{data['UUID']}.mobileprovision").write_bytes(signed_bytes(data))

    def decode(self, path):
        return cu_provisioning.decode_profile(path, use_security=False)

    def test_find_prefers_an_exact_app_id_then_the_newest(self):
        with TemporaryDirectory() as home:
            self.install(home, [
                profile(app_id=f"{TEAM}.*", uuid="AAAAAAAA-0000-0000-0000-000000000001", created=NOW),
                profile(uuid="AAAAAAAA-0000-0000-0000-000000000002", created=NOW - timedelta(days=9)),
                profile(uuid="AAAAAAAA-0000-0000-0000-000000000003", created=NOW - timedelta(days=2)),
                profile(uuid="AAAAAAAA-0000-0000-0000-000000000004", created=NOW, expires=NOW - timedelta(days=1)),
            ])
            path, data = cu_provisioning.find_profile(BUNDLE, team=TEAM, home=home, decode=self.decode, now=NOW)
            self.assertEqual(data["UUID"], "AAAAAAAA-0000-0000-0000-000000000003")
            self.assertTrue(path.name.endswith("0003.mobileprovision"))
            found = cu_provisioning.find_profile("io.other.app", team=TEAM, home=home, decode=self.decode, now=NOW)
            self.assertEqual(found[1]["UUID"], "AAAAAAAA-0000-0000-0000-000000000001")
            self.assertIsNone(cu_provisioning.find_profile(BUNDLE, containers=["iCloud.x"], home=home,
                                                           decode=self.decode, now=NOW))

    def test_automatic_signing_warns_when_a_wildcard_is_configured(self):
        with TemporaryDirectory() as home:
            wildcard = profile(app_id=f"{TEAM}.*", uuid="BBBBBBBB-0000-0000-0000-000000000001")
            exact = profile(uuid="BBBBBBBB-0000-0000-0000-000000000002")
            self.install(home, [wildcard, exact])
            problem = cu_provisioning.automatic_signing_problem(BUNDLE, TEAM, wildcard["UUID"].lower(), home=home,
                                                                decode=self.decode, now=NOW)
            self.assertIn(exact["UUID"], problem)
            self.assertIsNone(cu_provisioning.automatic_signing_problem(BUNDLE, TEAM, exact["UUID"], home=home,
                                                                        decode=self.decode, now=NOW))
            self.assertIsNone(cu_provisioning.automatic_signing_problem(BUNDLE, TEAM, "not-installed", home=home,
                                                                        decode=self.decode, now=NOW))

    def test_signing_entitlements_are_concrete(self):
        container = f"iCloud.{BUNDLE}"
        data = profile(containers=[container, "iCloud.other"],
                       extra={"com.apple.developer.kernel.increased-memory-limit": True,
                              "keychain-access-groups": [f"{TEAM}.*"]})
        result = cu_provisioning.signing_entitlements(data, BUNDLE, containers=[container])
        self.assertEqual(result, {
            "application-identifier": f"{TEAM}.{BUNDLE}", "com.apple.developer.team-identifier": TEAM,
            "get-task-allow": True, "com.apple.developer.kernel.increased-memory-limit": True,
            "com.apple.developer.icloud-container-identifiers": [container],
            "com.apple.developer.icloud-services": ["CloudKit"],
            "com.apple.developer.icloud-container-environment": "Development"})
        wildcard = cu_provisioning.signing_entitlements(profile(app_id=f"{TEAM}.*", development=False), BUNDLE)
        self.assertEqual(wildcard["application-identifier"], f"{TEAM}.{BUNDLE}")
        self.assertNotIn("com.apple.developer.icloud-services", wildcard)
        production = cu_provisioning.signing_entitlements(profile(containers=[container], development=False), BUNDLE)
        self.assertEqual(production["com.apple.developer.icloud-container-environment"], "Production")

    def test_pick_identity(self):
        certificate = b"certificate-der"
        import hashlib
        fingerprint = hashlib.sha1(certificate).hexdigest().upper()
        output = (f'  1) 0000000000000000000000000000000000000000 "Apple Development: Other"\n'
                  f'  2) {fingerprint} "Apple Development: Me (X)"\n     2 valid identities found\n')
        self.assertEqual(cu_provisioning.pick_identity(output, [certificate]), fingerprint)
        self.assertIsNone(cu_provisioning.pick_identity(output, [b"another"]))

    def test_build_manager_environment(self):
        environ = {"BUILD_MANAGER_SETTINGS": json.dumps({"apple.team": TEAM, "other": 1}),
                   "BUILD_MANAGER_IOS_DEVICES": json.dumps(["A", 3])}
        self.assertEqual(cu_provisioning.build_manager_settings(environ), {"apple.team": TEAM})
        self.assertEqual(cu_provisioning.build_manager_devices(environ), ["A"])
        self.assertEqual(cu_provisioning.build_manager_settings({"BUILD_MANAGER_SETTINGS": "{"}), {})
        self.assertEqual(cu_provisioning.build_manager_devices({}), [])

    def test_check_app_against_its_embedded_profile(self):
        container = f"iCloud.{BUNDLE}"
        with TemporaryDirectory() as folder:
            app = Path(folder) / "Port.app"
            app.mkdir()
            (app / "Info.plist").write_bytes(plistlib.dumps({"CFBundleIdentifier": BUNDLE}))
            (app / "embedded.mobileprovision").write_bytes(signed_bytes(profile(containers=[container])))
            signed = {"application-identifier": f"{TEAM}.{BUNDLE}", "com.apple.developer.team-identifier": TEAM,
                      "com.apple.developer.icloud-container-identifiers": [container],
                      "com.apple.developer.icloud-services": ["CloudKit"]}
            with mock.patch.object(cu_provisioning, "signed_entitlements", return_value=signed):
                self.assertEqual(cu_provisioning.check_app(app, containers=[container], now=NOW, decode=self.decode), [])
                (app / "embedded.mobileprovision").write_bytes(signed_bytes(profile()))
                problems = cu_provisioning.check_app(app, now=NOW, decode=self.decode)
                self.assertIn("does not authorize the signed", "\n".join(problems))

    def test_cli_check(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "p.mobileprovision"
            path.write_bytes(signed_bytes(profile(expires=datetime.now(timezone.utc) + timedelta(days=3))))
            with mock.patch("sys.stdout", new_callable=io.StringIO) as out:
                self.assertEqual(cu_provisioning.main(["check", "--profile", str(path), "--bundle-id", BUNDLE,
                                                       "--team", TEAM, "--json"]), 0)
            self.assertEqual(json.loads(out.getvalue())["problems"], [])
            with mock.patch("sys.stderr", new_callable=io.StringIO) as err:
                self.assertEqual(cu_provisioning.main(["check", "--profile", str(path), "--bundle-id", "x.y",
                                                       "--container", "iCloud.x"]), 1)
            self.assertIn("iCloud.x", err.getvalue())


def png(width, height):
    rows = b"".join(b"\0" + bytes((200, 40, 40)) * width for _ in range(height))

    def chunk(kind, payload):
        return struct.pack(">I", len(payload)) + kind + payload + struct.pack(">I", zlib.crc32(kind + payload))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)) +
            chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b""))


def png_size(path):
    data = Path(path).read_bytes()
    return struct.unpack(">II", data[16:24])


@unittest.skipUnless(shutil.which("sips"), "sips (macOS) is required")
class AppIconTests(unittest.TestCase):
    def test_catalog_holds_one_universal_1024_image(self):
        with TemporaryDirectory() as folder:
            source = Path(folder) / "art.png"
            source.write_bytes(png(64, 48))
            catalog = cu_app_icon.make_catalog(source, Path(folder) / "Port.xcassets")
            iconset = catalog / "AppIcon.appiconset"
            self.assertEqual(png_size(iconset / "AppIcon.png"), (1024, 1024))
            self.assertEqual(json.loads((iconset / "Contents.json").read_text())["images"],
                             [{"filename": "AppIcon.png", "idiom": "universal", "platform": "ios", "size": "1024x1024"}])
            self.assertEqual(json.loads((catalog / "Contents.json").read_text()), {"info": cu_app_icon.XCODE_INFO})

    def test_loose_icons_for_apps_without_a_catalog(self):
        with TemporaryDirectory() as folder:
            source = Path(folder) / "art.png"
            source.write_bytes(png(300, 300))
            app = Path(folder) / "Port.app"
            written = cu_app_icon.make_loose_icons(source, app)
            self.assertEqual([path.name for path in written], [name for name, _ in cu_app_icon.LOOSE_ICONS])
            self.assertEqual(png_size(app / "AppIcon83.5x83.5@2x~ipad.png"), (167, 167))

    def test_missing_source(self):
        with TemporaryDirectory() as folder, mock.patch("sys.stderr", new_callable=io.StringIO):
            self.assertEqual(cu_app_icon.main(["catalog", str(Path(folder) / "none.png"), str(Path(folder) / "x")]), 1)


@unittest.skipUnless(shutil.which("git"), "git is required")
class SourceRevisionTests(unittest.TestCase):
    def git(self, root, *args):
        subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True,
                       env=dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@e.invalid",
                                GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@e.invalid"))

    def test_revision_dirty_flag_and_outputs(self):
        with TemporaryDirectory() as folder:
            root = Path(folder) / "repo"
            root.mkdir()
            self.assertEqual(cu_source_revision.source_revision(root), "unknown")
            self.git(root, "init", "-q")
            (root / "a.txt").write_text("1")
            self.git(root, "add", "a.txt")
            self.git(root, "commit", "-q", "-m", "one")
            short = cu_source_revision.commit(root)
            full = cu_source_revision.commit(root, full=True)
            self.assertTrue(full.startswith(short) and len(full) == 40)
            self.assertEqual(cu_source_revision.source_revision(root), short)
            (root / "untracked.txt").write_text("x")
            self.assertEqual(cu_source_revision.source_revision(root), short)
            self.assertEqual(cu_source_revision.source_revision(root, untracked=True), short + "-dirty")
            (root / "a.txt").write_text("2")
            self.assertEqual(cu_source_revision.source_revision(root), short + "-dirty")
            self.assertEqual(cu_source_revision.source_revision(root, dirty_suffix="+local"), short + "+local")
            self.assertEqual(cu_source_revision.source_revision(root, env="REV", environ={"REV": "abc123"}), "abc123")
            self.assertEqual(cu_source_revision.source_revision(root, env="REV", environ={"REV": "bad value;"}),
                             short + "-dirty")

            plist = Path(folder) / "Info.plist"
            plist.write_bytes(plistlib.dumps({"CFBundleName": "Port"}, fmt=plistlib.FMT_BINARY))
            self.assertTrue(cu_source_revision.stamp_plist(plist, "abc"))
            self.assertFalse(cu_source_revision.stamp_plist(plist, "abc"))
            self.assertTrue(plist.read_bytes().startswith(b"bplist"))
            self.assertEqual(plistlib.loads(plist.read_bytes())["CUSourceRevision"], "abc")

            header = Path(folder) / "gen/rev.h"
            self.assertTrue(cu_source_revision.stamp_header(header, "abc", macro="FO2_SOURCE_REVISION"))
            self.assertFalse(cu_source_revision.stamp_header(header, "abc", macro="FO2_SOURCE_REVISION"))
            self.assertIn('#define FO2_SOURCE_REVISION "abc"', header.read_text())

            identity = Path(folder) / "PortBuild.json"
            self.assertEqual(cu_source_revision.main(["--root", str(root), "--json", str(identity),
                                                      "--field", "retail_manifest_sha256=\"00\""]), 0)
            self.assertEqual(json.loads(identity.read_text()), {
                "schema": 1, "source_commit": full, "source_revision": short + "-dirty",
                "retail_manifest_sha256": "00"})


class InfoPlistTests(unittest.TestCase):
    DEFINES = {"APP_NAME": "Port", "BUNDLE_ID": "$(PRODUCT_BUNDLE_IDENTIFIER)", "EXECUTABLE": "$(EXECUTABLE_NAME)",
               "VERSION": "0.1", "BUILD": "1", "BONJOUR_SERVICE": "_port._udp", "SCENE_DELEGATE": "PortScene",
               "SOURCE_REVISION": "unknown", "CLOUD_CONTAINER": "iCloud.io.example.port"}

    def test_the_base_needs_every_token(self):
        base = cu_info_plist.load(ROOT / "Info.base.plist")
        with self.assertRaises(cu_info_plist.PlistError) as caught:
            cu_info_plist.build(base, defines={"APP_NAME": "Port"})
        self.assertIn("BONJOUR_SERVICE", str(caught.exception))
        merged = cu_info_plist.build(base, defines=self.DEFINES)
        self.assertEqual(merged["NSMotionUsageDescription"], "Port uses your device’s motion to aim when you turn on gyro aiming.")
        self.assertEqual(merged["CFBundleIdentifier"], "$(PRODUCT_BUNDLE_IDENTIFIER)")
        roles = merged["UIApplicationSceneManifest"]["UISceneConfigurations"]
        self.assertEqual(roles["UIWindowSceneSessionRoleExternalDisplayNonInteractive"][0]["UISceneDelegateClassName"],
                         "CUExternalDisplaySceneDelegate")

    def test_overlay_and_removals(self):
        base = cu_info_plist.load(ROOT / "Info.base.plist")
        overlay = {"CFBundleVersion": "34", "UIApplicationSceneManifest": {"UIApplicationSupportsMultipleScenes": False},
                   "NOLF2RetailMode": "$(NOLF2_RETAIL_MODE)"}
        defines = {key: value for key, value in self.DEFINES.items() if key not in ("BONJOUR_SERVICE", "CLOUD_CONTAINER")}
        merged = cu_info_plist.build(base, [overlay], defines,
                                     ["NSBonjourServices", "NSLocalNetworkUsageDescription", "CUCloudSavesContainer",
                                      "UIApplicationSceneManifest/UISceneConfigurations/"
                                      "UIWindowSceneSessionRoleExternalDisplayNonInteractive", "Not/There"])
        self.assertEqual(merged["CFBundleVersion"], "34")
        self.assertNotIn("NSBonjourServices", merged)
        manifest = merged["UIApplicationSceneManifest"]
        self.assertFalse(manifest["UIApplicationSupportsMultipleScenes"])
        self.assertEqual(list(manifest["UISceneConfigurations"]), ["UIWindowSceneSessionRoleApplication"])
        self.assertEqual(merged["NOLF2RetailMode"], "$(NOLF2_RETAIL_MODE)")

    def test_cli_writes_a_lintable_plist(self):
        with TemporaryDirectory() as folder:
            output = Path(folder) / "Info.plist"
            arguments = ["--base", str(ROOT / "Info.base.plist"), "-o", str(output)]
            for key, value in self.DEFINES.items():
                arguments += ["--define", f"{key}={value}"]
            self.assertEqual(cu_info_plist.main(arguments), 0)
            if shutil.which("plutil"):
                subprocess.run(["plutil", "-lint", str(output)], check=True, capture_output=True)
            self.assertEqual(plistlib.loads(output.read_bytes())["CFBundleName"], "Port")

    def test_game_mode_keys(self):
        base = cu_info_plist.load(ROOT / "Info.base.plist")
        self.assertEqual(cu_info_plist.game_mode_problems(base), [])
        racing = dict(base, LSApplicationCategoryType="public.app-category.racing-games")
        self.assertEqual(cu_info_plist.game_mode_problems(racing), [])
        bare = {"LSApplicationCategoryType": "public.app-category.utilities", "GCSupportsGameMode": True}
        self.assertEqual(len(cu_info_plist.game_mode_problems(bare)), 2)
        with TemporaryDirectory() as folder:
            path = Path(folder) / "Info.plist"
            path.write_bytes(plistlib.dumps(bare))
            with contextlib.redirect_stderr(io.StringIO()) as errors:
                self.assertEqual(cu_info_plist.main(["--check", str(path)]), 1)
            self.assertIn("LSSupportsGameMode is not true", errors.getvalue())
            path.write_bytes(plistlib.dumps(base))
            self.assertEqual(cu_info_plist.main(["--check", str(path)]), 0)

    def test_entitlements_template(self):
        template = cu_info_plist.load(ROOT / "iCloud.entitlements")
        filled = cu_info_plist.build(template, defines={"CLOUD_CONTAINER": "iCloud.io.example.port",
                                                        "CLOUD_ENVIRONMENT": "Development"})
        self.assertEqual(filled, {"com.apple.developer.icloud-container-identifiers": ["iCloud.io.example.port"],
                                  "com.apple.developer.icloud-container-environment": "Development",
                                  "com.apple.developer.icloud-services": ["CloudKit"]})
        self.assertTrue(cu_provisioning.cloud_enabled(filled, "iCloud.io.example.port"))


class HelpTests(unittest.TestCase):
    def test_every_script_has_help(self):
        for script in ("cu_provisioning.py", "cu_app_icon.py", "cu_source_revision.py", "cu_info_plist.py",
                       "with_simulator.py"):
            done = subprocess.run([sys.executable, "-B", str(ROOT / "scripts" / script), "--help"],
                                  capture_output=True, text=True, timeout=60)
            self.assertEqual(done.returncode, 0, script)
            self.assertIn("usage:", done.stdout, script)


if __name__ == "__main__":
    unittest.main()
