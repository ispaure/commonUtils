#!/usr/bin/env python3
"""Write a NOLF2-shaped retail fixture and its manifest for test_retail_import.m.

usage: make_fixture.py OUTPUT [--nolf2 NOLF2_CHECKOUT]

OUTPUT/source holds the "installation", OUTPUT/manifest.json its manifest. With
--nolf2, NOLF2's own iosbuild/retail.py verifies the fixture against the
manifest first (read-only: no bytecode is written), so the import test proves
that CURetailImport accepts exactly what NOLF2's build-time checker accepts.
"""
import argparse
import hashlib
import json
from pathlib import Path
import sys

SEEDS = {"autoexec.cfg": "Defaults/autoexec.cfg", "Profiles/default.prf": "Defaults/default.prf"}
FILES = {
    "autoexec.cfg": b"bind w forward\n",
    "Profiles/default.prf": b"profile\n",
    "Game/Sound.REZ": b"rez" * 5000,
    "Game/Paths/Menu.TXT": b"menu\n",
}
GROUPS = {
    "Worlds": ([".dtx", ".dat"], {"A.DTX": b"a" * 70000, "sub/B.dat": b"b", "sub/c.DAT": b"c" * 3, "readme.txt": b"skip"}),
    "Sounds": ([".wav"], {"one.WAV": b"1" * 300000, "deep/er/two.wav": b"2"}),
}


def destination(name):
    if name.startswith("Game/"):
        return "Game/" + name[5:].lower()
    return SEEDS.get(name, name)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("output", type=Path)
    parser.add_argument("--nolf2", type=Path)
    args = parser.parse_args()
    source = args.output / "source"
    for name, data in FILES.items():
        (source / name).parent.mkdir(parents=True, exist_ok=True)
        (source / name).write_bytes(data)
    manifest = {"files": {name: sha(data) for name, data in FILES.items()}, "loose": {}}
    for group, (extensions, members) in GROUPS.items():
        lines = []
        for rel, data in members.items():
            (source / "Game" / group / rel).parent.mkdir(parents=True, exist_ok=True)
            (source / "Game" / group / rel).write_bytes(data)
            if Path(rel).suffix.lower() in extensions:
                lines.append((destination(f"Game/{group}/{rel}"), sha(data)))
        digest = hashlib.sha256()
        for dest, checksum in sorted(lines):
            digest.update((dest + "\0" + checksum + "\n").encode())
        manifest["loose"][group] = {"extensions": extensions, "count": len(lines), "sha256": digest.hexdigest()}
    (args.output / "manifest.json").write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n")
    if args.nolf2:
        sys.dont_write_bytecode = True
        sys.path.insert(0, str(args.nolf2 / "iosbuild"))
        import retail  # noqa: E402  NOLF2's checker
        checked = retail.inventory(source.resolve(), manifest)
        expected = {destination(name) for name in FILES}
        expected |= {destination(f"Game/{group}/{rel}") for group, (ext, members) in GROUPS.items()
                     for rel in members if Path(rel).suffix.lower() in ext}
        if set(checked) != expected:
            sys.exit(f"NOLF2 retail.py staged {sorted(checked)}, expected {sorted(expected)}")
        print("make_fixture: NOLF2 iosbuild/retail.py accepts the fixture")
    return 0


if __name__ == "__main__":
    sys.exit(main())
