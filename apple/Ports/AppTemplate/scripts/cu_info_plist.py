#!/usr/bin/env python3
"""Merge the shared Info.plist base with a port's own keys.

Dictionaries merge recursively; any other value in an overlay replaces the
base's. ``@NAME@`` tokens in strings are filled from ``--define NAME=VALUE``
and every token must be filled. ``--remove`` deletes a key path
(``/``-separated, e.g. ``NSBonjourServices`` or
``UIApplicationSceneManifest/UISceneConfigurations/UIWindowSceneSessionRoleExternalDisplayNonInteractive``).

    cu_info_plist.py --base ../AppTemplate/Info.base.plist --overlay ios/Info.port.plist \\
        --define APP_NAME=MyGame --define BUNDLE_ID='$(PRODUCT_BUNDLE_IDENTIFIER)' ... \\
        --remove UIFileSharingEnabled -o build/Info.plist

``--check Info.plist`` (alone) reports the keys a game port must declare
(Game Mode, below) and exits 1 when one is missing.

Xcode build settings such as ``$(PRODUCT_BUNDLE_IDENTIFIER)`` pass through
unchanged for the Xcode generator to expand.
"""
import argparse
import copy
from pathlib import Path
import plistlib
import re
import sys

TOKEN = re.compile(r"@([A-Z][A-Z0-9_]*)@")


class PlistError(ValueError):
    """Merge input or output problem."""


# iOS turns Game Mode on (CPU and GPU priority, lower Bluetooth latency for
# controllers and AirPods) only for an app that says it is a game:
# GCSupportsGameMode from iOS 18, LSSupportsGameMode from iOS 26, and a games
# category (public.app-category.games or one of its *-games subcategories).
GAME_MODE_KEYS = ("GCSupportsGameMode", "LSSupportsGameMode")


def game_mode_problems(data):
    """What keeps Game Mode off for this Info.plist dictionary (empty: nothing)."""
    problems = []
    category = data.get("LSApplicationCategoryType")
    if not isinstance(category, str) or not (category == "public.app-category.games"
                                             or (category.startswith("public.app-category.")
                                                 and category.endswith("-games"))):
        problems.append(f"LSApplicationCategoryType is {category!r}, not a games category")
    for key in GAME_MODE_KEYS:
        if data.get(key) is not True:
            problems.append(f"{key} is not true")
    return problems


def merge(base, overlay):
    """A new dictionary: base with overlay merged in (dicts recursively, other values replaced)."""
    result = copy.deepcopy(base)
    for key, value in overlay.items():
        if isinstance(value, dict) and isinstance(result.get(key), dict):
            result[key] = merge(result[key], value)
        else:
            result[key] = copy.deepcopy(value)
    return result


def remove(data, path):
    """Delete a '/'-separated key path; returns whether it existed."""
    parts = [part for part in path.split("/") if part]
    node = data
    for part in parts[:-1]:
        node = node.get(part) if isinstance(node, dict) else None
        if node is None:
            return False
    if not parts or not isinstance(node, dict) or parts[-1] not in node:
        return False
    del node[parts[-1]]
    return True


def fill(value, defines, missing):
    """Replace @NAME@ tokens throughout `value`; unknown names are added to `missing`."""
    if isinstance(value, str):
        def replace(match):
            name = match.group(1)
            if name in defines:
                return defines[name]
            missing.add(name)
            return match.group(0)
        return TOKEN.sub(replace, value)
    if isinstance(value, dict):
        return {fill(key, defines, missing): fill(item, defines, missing) for key, item in value.items()}
    if isinstance(value, list):
        return [fill(item, defines, missing) for item in value]
    return value


def build(base, overlays=(), defines=None, removals=()):
    """Merge, remove, then fill tokens. Raises PlistError for unfilled tokens."""
    data = copy.deepcopy(base)
    for overlay in overlays:
        data = merge(data, overlay)
    for path in removals:
        remove(data, path)
    missing = set()
    data = fill(data, dict(defines or {}), missing)
    if missing:
        raise PlistError("Define " + ", ".join(sorted(missing)) + " (or remove the keys that use them).")
    return data


def load(path):
    with Path(path).open("rb") as stream:
        data = plistlib.load(stream)
    if not isinstance(data, dict):
        raise PlistError(f"{path} is not a dictionary property list")
    return data


def _define(text):
    name, separator, value = text.partition("=")
    if not separator or not TOKEN.fullmatch(f"@{name}@"):
        raise argparse.ArgumentTypeError("expected NAME=VALUE with an upper-case NAME")
    return name, value


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--check", type=Path, help="Report what keeps Game Mode off in this Info.plist, then exit")
    parser.add_argument("--base", type=Path, help="Info.base.plist")
    parser.add_argument("--overlay", type=Path, action="append", default=[], help="Port keys (repeatable, in order)")
    parser.add_argument("--define", type=_define, action="append", default=[], help="Fill @NAME@ with VALUE")
    parser.add_argument("--remove", action="append", default=[], help="Delete a key path (repeatable)")
    parser.add_argument("--binary", action="store_true", help="Write a binary plist (default XML)")
    parser.add_argument("-o", "--output", type=Path)
    args = parser.parse_args(argv)
    if args.check:
        try:
            problems = game_mode_problems(load(args.check))
        except (OSError, PlistError, plistlib.InvalidFileException) as error:
            print(f"Info.plist: {error}", file=sys.stderr)
            return 1
        for problem in problems:
            print(f"{args.check}: {problem}", file=sys.stderr)
        return 1 if problems else 0
    if not args.base or not args.output:
        parser.error("--base and --output are required to merge")
    try:
        data = build(load(args.base), [load(path) for path in args.overlay], dict(args.define), args.remove)
        payload = plistlib.dumps(data, fmt=plistlib.FMT_BINARY if args.binary else plistlib.FMT_XML, sort_keys=True)
        if not args.output.is_file() or args.output.read_bytes() != payload:
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_bytes(payload)
    except (OSError, PlistError, plistlib.InvalidFileException, TypeError) as error:
        print(f"Info.plist: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
