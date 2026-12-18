#!/usr/bin/env python3
"""Make an iOS app icon from one source image with sips.

Writes an asset catalog with AppIcon.appiconset holding one universal
1024×1024 PNG (Xcode derives every other size), or, for apps built without
an asset catalog, the loose CFBundleIconFiles renditions directly into the
.app. A macOS .icns source is unpacked with iconutil and its largest image
is used.

    cu_app_icon.py catalog Source.png Build/App.xcassets [--name AppIcon] [--image-name AppIcon.png]
    cu_app_icon.py loose Source.icns Build/App.app

Exit status 1 with a message when the source can't be read.
"""
import argparse
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

XCODE_INFO = {"author": "xcode", "version": 1}
# CFBundleIconFiles renditions for apps without an asset catalog (Portal 2's
# Info.plist lists AppIcon60x60, AppIcon76x76 and AppIcon83.5x83.5).
LOOSE_ICONS = (("AppIcon60x60@2x.png", 120), ("AppIcon60x60@3x.png", 180),
               ("AppIcon76x76@2x~ipad.png", 152), ("AppIcon83.5x83.5@2x~ipad.png", 167))


def _sips(*arguments):
    subprocess.run(["sips", *map(str, arguments)], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)


def _source_png(source, work):
    """A PNG path for the source; .icns is unpacked and its largest image chosen."""
    source = Path(source)
    if not source.is_file():
        raise FileNotFoundError(f"Icon source {source} is missing")
    if source.suffix.lower() != ".icns":
        return source
    iconset = Path(work) / "source.iconset"
    subprocess.run(["iconutil", "-c", "iconset", "-o", str(iconset), str(source)], check=True,
                   stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    images = sorted(iconset.glob("icon_*.png"), key=lambda path: path.stat().st_size)
    if not images:
        raise ValueError(f"{source} holds no PNG image")
    return images[-1]


def render(source, destination, size):
    """Resample source to a size×size PNG at destination."""
    destination = Path(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    _sips("--resampleHeightWidth", size, size, "--setProperty", "format", "png", source, "--out", destination)
    return destination


def make_catalog(source, catalog, *, name="AppIcon", image_name="AppIcon.png", size=1024):
    """Write <catalog>/<name>.appiconset with a single universal iOS image. Returns the catalog path."""
    catalog = Path(catalog)
    iconset = catalog / f"{name}.appiconset"
    iconset.mkdir(parents=True, exist_ok=True)
    contents = catalog / "Contents.json"
    if not contents.exists():
        contents.write_text(json.dumps({"info": XCODE_INFO}, indent=2) + "\n")
    with tempfile.TemporaryDirectory() as work:
        render(_source_png(source, work), iconset / image_name, size)
    (iconset / "Contents.json").write_text(json.dumps({
        "images": [{"filename": image_name, "idiom": "universal", "platform": "ios", "size": f"{size}x{size}"}],
        "info": XCODE_INFO,
    }, indent=2) + "\n")
    return catalog


def make_loose_icons(source, app, *, renditions=LOOSE_ICONS):
    """Write CFBundleIconFiles renditions into an .app folder. Returns the written paths."""
    app = Path(app)
    written = []
    with tempfile.TemporaryDirectory() as work:
        png = _source_png(source, work)
        for file_name, size in renditions:
            written.append(render(png, app / file_name, size))
    return written


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    catalog = commands.add_parser("catalog", help="Asset catalog with one 1024 px universal icon")
    catalog.add_argument("source", type=Path)
    catalog.add_argument("catalog", type=Path, help="The .xcassets folder (created when missing)")
    catalog.add_argument("--name", default="AppIcon", help="App icon set name (ASSETCATALOG_COMPILER_APPICON_NAME)")
    catalog.add_argument("--image-name", default="AppIcon.png")
    catalog.add_argument("--size", type=int, default=1024)
    loose = commands.add_parser("loose", help="CFBundleIconFiles PNGs written into an .app")
    loose.add_argument("source", type=Path)
    loose.add_argument("app", type=Path)
    args = parser.parse_args(argv)
    if shutil.which("sips") is None:
        print("sips is unavailable: build the icon on macOS.", file=sys.stderr)
        return 1
    try:
        if args.command == "catalog":
            print(make_catalog(args.source, args.catalog, name=args.name, image_name=args.image_name, size=args.size))
        else:
            for path in make_loose_icons(args.source, args.app):
                print(path)
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        detail = getattr(error, "stderr", None)
        print(f"App icon: {error}{': ' + detail.decode(errors='replace').strip() if detail else ''}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
