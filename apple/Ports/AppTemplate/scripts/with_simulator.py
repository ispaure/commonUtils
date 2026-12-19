#!/usr/bin/env python3
"""Run a test command on Simulators, borrowed from the Build Manager or named, and clean up after it.

Without UUIDs (or with ``--lease N``) the Build Manager lends N shared Simulators
(``$BUILD_MANAGER_CLI simulator lease``) and resets each one when the command ends;
the command gets ``DEVICE`` (the first) and ``DEVICES`` (all, space-separated).
With UUIDs it runs on those devices and shuts them down when the command ends.

A port keeps a thin tests/ios/with_simulator.py that calls ``main()`` with its
lease purpose and defaults (AppTemplate.md shows it); the options below
override those defaults on the command line.
"""
import argparse
import json
import os
import re
import signal
import subprocess
import sys
from pathlib import Path

DEFAULT_PURPOSE = "with_simulator.py"
DEFAULT_MANAGER_ENV = "BUILD_MANAGER_CLI"
FAMILIES = ("iphone", "ipad", "duo")
UUID = re.compile(r"[0-9A-F]{8}(?:-[0-9A-F]{4}){3}-[0-9A-F]{12}")


def shutdown(simctl, device):
    result = subprocess.run([*simctl, "shutdown", device], capture_output=True,
                            text=True, timeout=60)
    if result.returncode == 0:
        return

    # simctl can report an error if the test already shut the device down.
    inventory = subprocess.run([*simctl, "list", "devices", device, "-j"],
                               capture_output=True, text=True, timeout=30)
    if inventory.returncode == 0:
        groups = json.loads(inventory.stdout)["devices"]
        if any(item["udid"].upper() == device and item["state"] == "Shutdown"
               for group in groups.values() for item in group):
            return
    result.check_returncode()


def terminate(simctl, device, bundle_ids):
    """Stop the app under test before shutdown; an app that isn't running is fine."""
    for bundle_id in bundle_ids:
        subprocess.run([*simctl, "terminate", device, bundle_id], capture_output=True, text=True, timeout=30)


def lease(args, command):
    """Borrow the next of ``args.lease`` Simulators, then run the command on all of them."""
    if len(args.leased) == args.lease:
        environment = dict(os.environ, DEVICE=args.leased[0], DEVICES=" ".join(args.leased))
        try:
            return subprocess.run(command, env=environment).returncode
        except OSError as error:
            print(f"Could not start test command: {error}", file=sys.stderr)
            return 1
    cli = os.environ.get(args.manager_env)
    if not cli:
        print(f"Name the Simulator UUIDs, or set {args.manager_env} to the Build Manager's "
              ".venv/bin/build-manager so it lends shared ones.", file=sys.stderr)
        return 2
    # The Manager runs this script again inside each lease, with every option spelled out.
    again = [sys.executable, "-B", str(Path(__file__).resolve()), "--lease", str(args.lease),
             "--family", args.family, "--purpose", args.purpose, "--manager-env", args.manager_env,
             *([f"--project={args.project}"] if args.project else []), *(["--fresh"] if args.fresh else []),
             *(f"--leased={device}" for device in args.leased), "--leased={udid}"]
    lent = [cli, "simulator", "lease", "--family", args.family, "--purpose", args.purpose,
            *(["--project", args.project] if args.project else []),
            *(["--fresh"] if args.fresh else []), "--", *again, "--", *command]
    try:
        return subprocess.run(lent).returncode
    except OSError as error:
        print(f"Could not run {cli}: {error}", file=sys.stderr)
        return 1


def parser_for(purpose, default_family, manager_env):
    parser = argparse.ArgumentParser(
        prog=Path(sys.argv[0]).name if sys.argv and sys.argv[0] else "with_simulator.py",
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter,
        usage="%(prog)s [--lease [N]] [--family F] [--fresh] | [--set PATH] UUID [UUID ...] -- command [args ...]"
    )
    parser.add_argument("--set", dest="device_set", type=Path, help="Private simctl device set")
    parser.add_argument("--lease", type=int, nargs="?", const=1, metavar="N",
                        help="Borrow N shared Simulators from the Build Manager (the default without UUIDs: 1)")
    parser.add_argument("--family", choices=FAMILIES, default=default_family,
                        help=f"Kind of Simulator to borrow (default: {default_family})")
    parser.add_argument("--fresh", action="store_true", help="Borrow erased Simulators")
    parser.add_argument("--purpose", default=purpose,
                        help=f"Why the lease is held, shown by 'simulator list' (default: {purpose})")
    parser.add_argument("--project", help="Build Manager project of the lease (default: BUILD_MANAGER_PROJECT_ID)")
    parser.add_argument("--manager-env", default=manager_env, metavar="NAME",
                        help=f"Environment variable naming the Build Manager CLI (default: {manager_env})")
    parser.add_argument("--terminate", action="append", default=[], metavar="BUNDLE_ID",
                        help="Terminate this app on named Simulators before shutting them down (repeatable)")
    parser.add_argument("--leased", action="append", default=[], help=argparse.SUPPRESS)
    parser.add_argument("devices", nargs="*", metavar="UUID", help="Owned Simulator device UUIDs")
    return parser


def main(argv=None, *, purpose=DEFAULT_PURPOSE, default_family="iphone", manager_env=DEFAULT_MANAGER_ENV,
         terminate_bundle_ids=()):
    """Run the harness. ``argv`` defaults to sys.argv[1:]; keyword arguments are the port's defaults."""
    argv = list(sys.argv[1:] if argv is None else argv)
    parser = parser_for(purpose, default_family, manager_env)
    if argv in (["-h"], ["--help"]):
        parser.print_help()
        return 0
    if "--" not in argv:
        parser.error("Supply the test command after --")
    boundary = argv.index("--")
    command = argv[boundary + 1:]
    if not command:
        parser.error("Supply the test command after --")
    args = parser.parse_args(argv[:boundary])
    bundle_ids = list(dict.fromkeys([*terminate_bundle_ids, *args.terminate]))
    if not args.devices:
        if args.device_set:
            parser.error("A private device set needs explicit Simulator UUIDs")
        if args.lease is None:
            args.lease = 1
        if args.lease < 1:
            parser.error("--lease needs at least one Simulator")
        return lease(args, command)
    if args.lease or args.fresh:
        parser.error("Either name Simulator UUIDs or borrow with --lease, not both")
    uuids = list(dict.fromkeys(device.upper() for device in args.devices))
    for device in uuids:
        if not UUID.fullmatch(device):
            parser.error(f"Expected an explicit Simulator UUID, got {device}")

    simctl = ["xcrun", "simctl"]
    if args.device_set:
        simctl.extend(["--set", str(args.device_set.resolve())])

    child = None
    pending_signal = None

    def forward(signum, _frame):
        nonlocal pending_signal
        if child is None:
            pending_signal = signum
        else:
            child.send_signal(signum)

    for signum in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
        signal.signal(signum, forward)

    status = 1
    cleanup_failed = False
    try:
        child = subprocess.Popen(command)
        if pending_signal is not None:
            child.send_signal(pending_signal)
        status = child.wait()
    except OSError as error:
        print(f"Could not start test command: {error}", file=sys.stderr)
    finally:
        for device in uuids:
            try:
                terminate(simctl, device, bundle_ids)
                shutdown(simctl, device)
            except (OSError, subprocess.SubprocessError, ValueError, KeyError) as error:
                cleanup_failed = True
                detail = getattr(error, "stderr", None) or str(error)
                print(f"Could not shut down Simulator {device}: {detail.strip()}", file=sys.stderr)

    if status < 0:
        return 128 - status
    return status or int(cleanup_failed)


if __name__ == "__main__":
    sys.exit(main())
