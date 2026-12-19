"""scripts/with_simulator.py: borrowing shared Simulators from the Build Manager, and owned Simulators.

Ported from NOLF2's tests/unit/test_with_simulator.py; the same assertions also
run through the thin port wrapper documented in AppTemplate.md.
Run from apple/Ports/AppTemplate: python3 -m unittest discover -s tests
"""
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
SHARED = SCRIPTS / "with_simulator.py"

FAKE_MANAGER = """#!/usr/bin/env python3
import os, subprocess, sys
argv = sys.argv[1:]
boundary = argv.index("--")
level = int(os.environ.get("FAKE_LEVEL", "0")) + 1
udid = f"0000000{level}-0000-0000-0000-000000000000"
with open(os.environ["FAKE_LOG"], "a") as log:
    log.write(" ".join(argv[:boundary]) + "\\n")
command = [part.replace("{udid}", udid) for part in argv[boundary + 1:]]
sys.exit(subprocess.run(command, env=dict(os.environ, FAKE_LEVEL=str(level))).returncode)
"""

FAKE_XCRUN = """#!/usr/bin/env python3
import json, os, sys
with open(os.environ["FAKE_XCRUN_LOG"], "a") as log:
    log.write(" ".join(sys.argv[1:]) + "\\n")
words = sys.argv[2:]
if words[:1] == ["--set"]:
    words = words[2:]
if words[:1] == ["shutdown"] and os.environ.get("FAKE_SHUTDOWN_FAILS"):
    sys.exit(149)
if words[:1] == ["list"]:
    print(json.dumps({"devices": {"ios": [{"udid": words[2], "state": os.environ.get("FAKE_STATE", "Booted")}]}}))
"""

# The thin wrapper a port keeps at tests/ios/with_simulator.py (AppTemplate.md).
WRAPPER = '''#!/usr/bin/env python3
"""Run a test command on Simulators: commonUtils' shared harness with this port's defaults."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "vendor/commonUtils/apple/Ports/AppTemplate/scripts"))
import with_simulator  # noqa: E402

if __name__ == "__main__":
    sys.exit(with_simulator.main(purpose="tests/ios/with_simulator.py", default_family="iphone"))
'''


class Harness:
    def __init__(self, folder):
        self.folder = Path(folder)
        self.log = self.folder / "leases.log"
        self.xcrun_log = self.folder / "xcrun.log"
        port = self.folder / "port"
        vendor = port / "vendor/commonUtils/apple/Ports/AppTemplate"
        vendor.mkdir(parents=True)
        (vendor / "scripts").symlink_to(SCRIPTS)
        self.wrapper = port / "tests/ios/with_simulator.py"
        self.wrapper.parent.mkdir(parents=True)
        self.wrapper.write_text(WRAPPER)
        bin_dir = self.folder / "bin"
        bin_dir.mkdir()
        (bin_dir / "xcrun").write_text(FAKE_XCRUN)
        (bin_dir / "xcrun").chmod(0o755)
        self.path = f"{bin_dir}{os.pathsep}{os.environ.get('PATH', '')}"

    def run(self, script, *args, manager=True, manager_env="BUILD_MANAGER_CLI", extra=None):
        environment = {k: v for k, v in os.environ.items() if k not in ("BUILD_MANAGER_CLI", "PORT_MANAGER")}
        environment.update(FAKE_LOG=str(self.log), FAKE_XCRUN_LOG=str(self.xcrun_log), PATH=self.path)
        environment.update(extra or {})
        if manager:
            cli = self.folder / "build-manager"
            cli.write_text(FAKE_MANAGER)
            cli.chmod(0o755)
            environment[manager_env] = str(cli)
        done = subprocess.run([sys.executable, "-B", str(script), *args], env=environment,
                              capture_output=True, text=True, timeout=60)
        leases = self.log.read_text().splitlines() if self.log.exists() else []
        calls = self.xcrun_log.read_text().splitlines() if self.xcrun_log.exists() else []
        return done, leases, calls


class WithSimulatorLeaseTests(unittest.TestCase):
    def setUp(self):
        self._folder = TemporaryDirectory()
        self.harness = Harness(self._folder.name)

    def tearDown(self):
        self._folder.cleanup()

    def check_lease(self, script, expected_purpose):
        done, leases, _ = self.harness.run(script, "--lease", "2", "--family", "ipad", "--",
                                           sys.executable, "-c",
                                           "import os; print(os.environ['DEVICES']); raise SystemExit(7)")
        self.assertEqual(done.returncode, 7, done.stderr)
        self.assertEqual(done.stdout.split(), ["00000001-0000-0000-0000-000000000000",
                                               "00000002-0000-0000-0000-000000000000"])
        self.assertEqual(leases, [f"simulator lease --family ipad --purpose {expected_purpose}"] * 2)

    def test_without_uuids_it_borrows_from_the_manager_and_keeps_the_exit_code(self):
        self.check_lease(self.harness.wrapper, "tests/ios/with_simulator.py")

    def test_the_shared_script_runs_alone_with_its_generic_purpose(self):
        self.check_lease(SHARED, "with_simulator.py")

    def test_device_is_the_first_lease(self):
        done, leases, _ = self.harness.run(self.harness.wrapper, "--", sys.executable, "-c",
                                           "import os; print(os.environ['DEVICE'], os.environ['DEVICES'])")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(done.stdout.split(), ["00000001-0000-0000-0000-000000000000"] * 2)
        self.assertEqual(leases, ["simulator lease --family iphone --purpose tests/ios/with_simulator.py"])

    def test_options_override_the_port_defaults_and_reach_every_lease(self):
        done, leases, _ = self.harness.run(self.harness.wrapper, "--lease", "2", "--family", "duo", "--fresh",
                                           "--purpose", "smoke", "--project", "nolf2", "--manager-env",
                                           "PORT_MANAGER", "--", "true", manager_env="PORT_MANAGER")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(leases, ["simulator lease --family duo --purpose smoke --project nolf2 --fresh"] * 2)

    def test_without_uuids_or_the_manager_it_says_what_to_do(self):
        done, _, _ = self.harness.run(self.harness.wrapper, "--", "true", manager=False)
        self.assertEqual(done.returncode, 2)
        self.assertIn("BUILD_MANAGER_CLI", done.stderr)

    def test_a_private_device_set_still_needs_uuids(self):
        done, _, _ = self.harness.run(self.harness.wrapper, "--set", "/tmp/set", "--", "true")
        self.assertEqual(done.returncode, 2)
        self.assertIn("explicit Simulator UUIDs", done.stderr)

    def test_usage_errors(self):
        for args, message in ((("true",), "after --"), (("--",), "after --"),
                              (("--lease", "0", "--", "true"), "at least one"),
                              (("--lease", "1", "0A1B2C3D-0000-0000-0000-000000000000", "--", "true"), "not both"),
                              (("not-a-uuid", "--", "true"), "explicit Simulator UUID")):
            done, _, _ = self.harness.run(self.harness.wrapper, *args)
            self.assertEqual(done.returncode, 2, args)
            self.assertIn(message, done.stderr, args)

    def test_help(self):
        done, _, _ = self.harness.run(self.harness.wrapper, "--help")
        self.assertEqual(done.returncode, 0)
        self.assertIn("--terminate", done.stdout)


class WithSimulatorOwnedDeviceTests(unittest.TestCase):
    def setUp(self):
        self._folder = TemporaryDirectory()
        self.harness = Harness(self._folder.name)

    def tearDown(self):
        self._folder.cleanup()

    def test_named_devices_are_shut_down_after_the_command(self):
        device = "0a1b2c3d-4e5f-6071-8293-a4b5c6d7e8f9"
        done, leases, calls = self.harness.run(self.harness.wrapper, "--terminate", "io.example.app", device,
                                               device.upper(), "--", "sh", "-c", "exit 3")
        self.assertEqual(done.returncode, 3, done.stderr)
        self.assertEqual(leases, [])
        upper = device.upper()
        self.assertEqual(calls, [f"simctl terminate {upper} io.example.app", f"simctl shutdown {upper}"])

    def test_a_device_the_test_already_shut_down_is_not_an_error(self):
        device = "0A1B2C3D-4E5F-6071-8293-A4B5C6D7E8F9"
        done, _, calls = self.harness.run(self.harness.wrapper, device, "--", "true",
                                          extra={"FAKE_SHUTDOWN_FAILS": "1", "FAKE_STATE": "Shutdown"})
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(calls, [f"simctl shutdown {device}", f"simctl list devices {device} -j"])

    def test_a_failed_shutdown_fails_a_passing_command(self):
        device = "0A1B2C3D-4E5F-6071-8293-A4B5C6D7E8F9"
        done, _, _ = self.harness.run(self.harness.wrapper, "--set", str(self.harness.folder), device, "--", "true",
                                      extra={"FAKE_SHUTDOWN_FAILS": "1"})
        self.assertEqual(done.returncode, 1)
        self.assertIn("Could not shut down Simulator", done.stderr)
        _, _, calls = self.harness.run(self.harness.wrapper, device, "--", "true")
        self.assertIn(f"simctl --set {self.harness.folder.resolve()} shutdown {device}", calls)

    def test_a_signal_ending_the_command_maps_to_128_plus_the_signal(self):
        device = "0A1B2C3D-4E5F-6071-8293-A4B5C6D7E8F9"
        done, _, _ = self.harness.run(self.harness.wrapper, device, "--", "sh", "-c", "kill -TERM $$")
        self.assertEqual(done.returncode, 128 + 15)


if __name__ == "__main__":
    unittest.main()
