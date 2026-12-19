#!/usr/bin/env python3
"""Check Apple provisioning profiles and signing entitlements for an iOS port.

Decodes a .mobileprovision (``security cms -D``, or the embedded plist when
``security`` is unavailable), checks the team, the bundle identifier
(including ``TEAM.*`` and ``TEAM.prefix.*`` wildcards), the expiry, the
provisioned devices and the iCloud containers, finds the best installed
profile, derives concrete signing entitlements from a profile, and reads a
signed app's entitlements.

    cu_provisioning.py check --profile X.mobileprovision --bundle-id io.example.app \\
        --team ABCDE12345 --container iCloud.io.example.app --device 00008110-...
    cu_provisioning.py find --bundle-id io.example.app [--container ...] [--device ...]
    cu_provisioning.py app --app Build/App.app [--container ...]

Exit status: 0 when every check passes, 1 with one problem per line on
stderr otherwise, 2 for usage errors.
"""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import plistlib
import subprocess
import sys

PROFILE_DIRECTORIES = ("Library/Developer/Xcode/UserData/Provisioning Profiles",
                       "Library/MobileDevice/Provisioning Profiles")
MEMORY_ENTITLEMENTS = ("com.apple.developer.kernel.increased-memory-limit",
                       "com.apple.developer.kernel.extended-virtual-addressing")
CONTAINERS_KEY = "com.apple.developer.icloud-container-identifiers"
SERVICES_KEY = "com.apple.developer.icloud-services"
ENVIRONMENT_KEY = "com.apple.developer.icloud-container-environment"


class ProfileError(ValueError):
    """A profile could not be read."""


def _utc(value):
    if not isinstance(value, datetime):
        return None
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


def _plist_from_signed_bytes(data):
    # A profile is CMS-signed DER whose content is a plain XML plist.
    start, end = data.find(b"<?xml"), data.rfind(b"</plist>")
    if start < 0 or end < start:
        raise ProfileError("No property list inside the provisioning profile")
    return plistlib.loads(data[start:end + len(b"</plist>")])


def decode_profile(path, *, use_security=True):
    """Return the profile's property list as a dict."""
    data = Path(path).read_bytes()
    if use_security:
        try:
            result = subprocess.run(["security", "cms", "-D"], input=data, capture_output=True, timeout=60)
            if result.returncode == 0 and result.stdout:
                return plistlib.loads(result.stdout)
        except (OSError, subprocess.SubprocessError, plistlib.InvalidFileException):
            pass
    try:
        return _plist_from_signed_bytes(data)
    except (plistlib.InvalidFileException, ValueError) as error:
        raise ProfileError(f"Could not decode {path}: {error}") from None


def installed_profiles(home=None):
    """Yield (uuid, path) for every installed profile (Xcode's and MobileDevice's folders)."""
    base = Path(home) if home else Path.home()
    for directory in PROFILE_DIRECTORIES:
        folder = base / directory
        if folder.is_dir():
            for candidate in sorted(folder.glob("*.mobileprovision")):
                yield candidate.stem, candidate


def normalize_device(udid):
    return udid.replace("-", "").upper()


def application_identifier(profile):
    return profile.get("Entitlements", {}).get("application-identifier", "")


def bundle_scope(app_id, bundle_id, team=None):
    """'exact', 'wildcard' or None: how the profile's application-identifier covers bundle_id."""
    prefix, _, pattern = app_id.partition(".")
    if not prefix or not pattern or (team and prefix != team):
        return None
    if pattern == bundle_id:
        return "exact"
    if pattern == "*" or (pattern.endswith(".*") and bundle_id.startswith(pattern[:-1])):
        return "wildcard"
    return None


def cloud_enabled(entitlements, container, *, provisioning=False):
    """True when the entitlements carry `container` with CloudKit (a profile may grant services '*')."""
    services = entitlements.get(SERVICES_KEY, [])
    allows_cloudkit = (isinstance(services, list) and "CloudKit" in services) or (provisioning and services == "*")
    return container in entitlements.get(CONTAINERS_KEY, []) and allows_cloudkit


def check_profile(profile, bundle_id, *, team=None, containers=(), devices=(), development=None,
                  platform="iOS", now=None):
    """Return a list of problems (empty when the profile fits)."""
    problems = []
    entitlements = profile.get("Entitlements", {})
    now = now or datetime.now(timezone.utc)
    expiry = _utc(profile.get("ExpirationDate"))
    if not expiry or expiry <= now:
        problems.append(f"The profile {profile.get('UUID', '?')} has expired or has no expiry date.")
    if platform and platform not in profile.get("Platform", [platform]):
        problems.append(f"The profile is not for {platform}.")
    if team and (team not in profile.get("TeamIdentifier", []) or
                 entitlements.get("com.apple.developer.team-identifier", team) != team):
        problems.append(f"The profile belongs to another team than {team}.")
    if not bundle_scope(application_identifier(profile), bundle_id, team):
        problems.append(f"The profile ({application_identifier(profile) or 'no application identifier'}) "
                        f"does not authorize {bundle_id}.")
    if development is not None and bool(entitlements.get("get-task-allow")) != development:
        problems.append("Expected a development profile." if development else "Expected a distribution profile.")
    for container in containers:
        if not cloud_enabled(entitlements, container, provisioning=True):
            problems.append(f"The profile has no {container} iCloud container with CloudKit. "
                            "Enable iCloud for the App ID and regenerate the profile.")
    if devices and not profile.get("ProvisionsAllDevices"):
        covered = {normalize_device(value) for value in profile.get("ProvisionedDevices", [])}
        for device in devices:
            if normalize_device(device) not in covered:
                problems.append(f"Device {device} is not in the profile. Register it and regenerate the profile.")
    return problems


def find_profile(bundle_id, *, team=None, containers=(), devices=(), development=True, home=None,
                 decode=decode_profile, now=None):
    """Best installed profile for bundle_id: an exact App ID first, then the newest. Returns (path, profile) or None."""
    best, best_rank = None, None
    for _, path in installed_profiles(home):
        try:
            profile = decode(path)
        except (OSError, ProfileError):
            continue
        if check_profile(profile, bundle_id, team=team, containers=containers, devices=devices,
                         development=development, now=now):
            continue
        exact = bundle_scope(application_identifier(profile), bundle_id, team) == "exact"
        created = _utc(profile.get("CreationDate")) or datetime.min.replace(tzinfo=timezone.utc)
        rank = (exact, created)
        if best_rank is None or rank > best_rank:
            best, best_rank = (path, profile), rank
    return best


def automatic_signing_problem(bundle_id, team, configured_uuid, *, home=None, decode=decode_profile, now=None):
    """Problem text when Xcode's automatic signing would not use the configured profile, else None.

    Automatic signing prefers a current profile made for the exact App ID over
    a team wildcard (TEAM.*). Configuring the wildcard therefore builds without
    the exact profile's capabilities (iCloud) and only fails a post-build check.
    """
    now = now or datetime.now(timezone.utc)
    installed = list(installed_profiles(home))
    if not any(uuid.lower() == configured_uuid.lower() for uuid, _ in installed):
        return None
    exact = []
    for uuid, path in installed:
        try:
            profile = decode(path)
        except (OSError, ProfileError):
            continue
        expiry = _utc(profile.get("ExpirationDate"))
        if application_identifier(profile) == f"{team}.{bundle_id}" and expiry and expiry > now:
            exact.append(uuid)
    if exact and configured_uuid.lower() not in {uuid.lower() for uuid in exact}:
        return (f"Xcode will sign with the profile made for {bundle_id} ({exact[0]}), not the configured one. "
                "Set that UUID as the installed development profile in project settings.")
    return None


def signing_entitlements(profile, bundle_id, *, containers=None, capabilities=MEMORY_ENTITLEMENTS):
    """Concrete entitlements to sign bundle_id with this profile, as Xcode would.

    The profile grants wildcards (application identifier, services '*', a list
    of environments); the signature needs concrete values. iCloud is included
    when the profile carries one of `containers` (None: all of its containers).
    """
    granted = profile.get("Entitlements", {})
    prefix = application_identifier(profile).partition(".")[0]
    development = granted.get("get-task-allow") is True
    result = {"application-identifier": f"{prefix}.{bundle_id}"}
    for key in ("com.apple.developer.team-identifier", "get-task-allow"):
        if key in granted:
            result[key] = granted[key]
    for key in capabilities:
        if granted.get(key) is True:
            result[key] = True
    available = list(granted.get(CONTAINERS_KEY, []))
    chosen = available if containers is None else [value for value in containers if value in available]
    services = granted.get(SERVICES_KEY, [])
    if chosen and (services == "*" or "CloudKit" in services):
        environments = granted.get(ENVIRONMENT_KEY, [])
        if isinstance(environments, str):
            environments = [environments]
        wanted = "Development" if development else "Production"
        result[CONTAINERS_KEY] = chosen
        result[SERVICES_KEY] = ["CloudKit"]
        result[ENVIRONMENT_KEY] = wanted if wanted in environments or not environments else environments[0]
    return result


def pick_identity(find_identity_output, certificates):
    """SHA-1 of the first keychain identity whose certificate the profile lists, or None."""
    allowed = {hashlib.sha1(der).hexdigest().upper() for der in certificates}
    for line in find_identity_output.splitlines():
        fields = line.split()
        if len(fields) > 1 and fields[1].upper() in allowed:
            return fields[1].upper()
    return None


def keychain_identity(profile):
    found = subprocess.run(["security", "find-identity", "-v", "-p", "codesigning"],
                           capture_output=True, text=True, check=True, timeout=60).stdout
    return pick_identity(found, profile.get("DeveloperCertificates", []))


def signed_entitlements(app):
    """Entitlements of a signed bundle (codesign's XML output)."""
    output = subprocess.run(["codesign", "--display", "--xml", "--entitlements", "-", str(app)],
                            capture_output=True, check=True, timeout=60).stdout
    return plistlib.loads(output) if output.strip() else {}


def check_app(app, *, containers=(), devices=(), now=None, decode=decode_profile):
    """Problems of a signed device app against its embedded profile."""
    app = Path(app)
    problems = []
    info = plistlib.loads((app / "Info.plist").read_bytes())
    embedded = app / "embedded.mobileprovision"
    if not embedded.is_file():
        return [f"{app.name} has no embedded.mobileprovision."]
    profile = decode(embedded)
    entitlements = signed_entitlements(app)
    team = entitlements.get("com.apple.developer.team-identifier")
    bundle_id = info.get("CFBundleIdentifier", "")
    if entitlements.get("application-identifier") != f"{team}.{bundle_id}":
        problems.append("The signed application identifier does not match the bundle identifier.")
    problems += check_profile(profile, bundle_id, team=team, containers=containers, devices=devices, now=now)
    for container in containers:
        if not cloud_enabled(entitlements, container):
            problems.append(f"The app was signed without the {container} iCloud container.")
    for container in entitlements.get(CONTAINERS_KEY, []):
        if not cloud_enabled(profile.get("Entitlements", {}), container, provisioning=True):
            problems.append(f"The embedded profile does not authorize the signed {container} container.")
    return problems


def build_manager_settings(environ=None):
    """The apple.* signing settings Build Manager passes in BUILD_MANAGER_SETTINGS (empty outside it)."""
    environ = os.environ if environ is None else environ
    try:
        values = json.loads(environ.get("BUILD_MANAGER_SETTINGS") or "{}")
    except ValueError:
        return {}
    return {key: value for key, value in values.items() if key.startswith("apple.")} if isinstance(values, dict) else {}


def build_manager_devices(environ=None):
    """Device UDIDs Build Manager selected (BUILD_MANAGER_IOS_DEVICES, a JSON list)."""
    environ = os.environ if environ is None else environ
    try:
        devices = json.loads(environ.get("BUILD_MANAGER_IOS_DEVICES") or "[]")
    except ValueError:
        return []
    return [value for value in devices if isinstance(value, str)] if isinstance(devices, list) else []


def _report(problems, payload, as_json):
    if as_json:
        print(json.dumps(dict(payload, problems=problems), indent=2, default=str))
    else:
        for problem in problems:
            print(problem, file=sys.stderr)
    return 1 if problems else 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    check = commands.add_parser("check", help="Check one profile file or installed UUID")
    source = check.add_mutually_exclusive_group(required=True)
    source.add_argument("--profile", type=Path, help="A .mobileprovision file")
    source.add_argument("--uuid", help="An installed profile UUID")
    find = commands.add_parser("find", help="Pick the best installed profile")
    app = commands.add_parser("app", help="Check a signed .app against its embedded profile")
    app.add_argument("--app", type=Path, required=True)
    for sub in (check, find):
        sub.add_argument("--bundle-id", required=True)
        sub.add_argument("--team", help="Required team identifier")
        kind = sub.add_mutually_exclusive_group()
        kind.add_argument("--development", dest="development", action="store_true", default=None)
        kind.add_argument("--distribution", dest="development", action="store_false")
    for sub in (check, find, app):
        sub.add_argument("--container", action="append", default=[], help="Required iCloud container (repeatable)")
        sub.add_argument("--device", action="append", default=[], help="Required device UDID (repeatable)")
        sub.add_argument("--manager-devices", action="store_true",
                         help="Also require Build Manager's selected devices (BUILD_MANAGER_IOS_DEVICES)")
        sub.add_argument("--json", action="store_true", help="Print the result as JSON")
    args = parser.parse_args(argv)
    devices = list(args.device) + (build_manager_devices() if args.manager_devices else [])
    try:
        if args.command == "app":
            return _report(check_app(args.app, containers=args.container, devices=devices),
                           {"app": str(args.app)}, args.json)
        if args.command == "find":
            development = True if args.development is None else args.development
            found = find_profile(args.bundle_id, team=args.team, containers=args.container, devices=devices,
                                 development=development)
            if not found:
                return _report([f"No installed, current profile covers {args.bundle_id} with the requested "
                                "team, containers and devices."], {}, args.json)
            path, profile = found
            if args.json:
                print(json.dumps({"path": str(path), "uuid": profile.get("UUID"), "problems": []}, indent=2))
            else:
                print(path)
            return 0
        path = args.profile
        if args.uuid:
            path = next((candidate for uuid, candidate in installed_profiles() if uuid.lower() == args.uuid.lower()),
                        None)
            if path is None:
                return _report([f"Profile {args.uuid} is not installed."], {}, args.json)
        profile = decode_profile(path)
        problems = check_profile(profile, args.bundle_id, team=args.team, containers=args.container,
                                 devices=devices, development=args.development)
        return _report(problems, {"path": str(path), "uuid": profile.get("UUID"),
                                  "expires": profile.get("ExpirationDate")}, args.json)
    except (OSError, ProfileError, subprocess.SubprocessError, plistlib.InvalidFileException) as error:
        print(error, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
