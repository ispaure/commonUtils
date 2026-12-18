"""Native sources for the room screens: the winner celebration.

Pass ``APPLE_SOURCES`` to ``integrations.rooms.native_build.install_apple_room_drivers``
as ``extra_sources`` (or compile them yourself), and call ``install_android_sources``
with the generated app's ``src/main/java`` folder.
"""

from pathlib import Path
import shutil

NATIVE = Path(__file__).with_name("native")
APPLE_SOURCES = (NATIVE / "ios" / "WinnerConfetti.m",)
ANDROID_SOURCES = (NATIVE / "android" / "WinnerConfetti.java",)


def install_android_sources(java):
    package = Path(java) / "io/github/ispaure/commonutils"
    package.mkdir(parents=True, exist_ok=True)
    for source in ANDROID_SOURCES:
        shutil.copyfile(source, package / source.name)
