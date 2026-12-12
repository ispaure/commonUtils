"""Library names Qt's bundled FFmpeg media backend needs on Linux."""

# ----------------------------------------------------------------------------------------------------------------------
# AUTHORSHIP INFORMATION - THIS FILE BELONGS TO MARC-ANDRE VOYER HELPER FUNCTIONS CODEBASE

__author__ = 'Marc-André Voyer'
__copyright__ = 'Copyright (C) 2026, Marc-André Voyer'
__license__ = "MIT License"
__maintainer__ = 'Marc-André Voyer'
__email__ = 'marcandre.voyer@gmail.com'
__status__ = 'Production'

# ----------------------------------------------------------------------------------------------------------------------

import ctypes
import os
from pathlib import Path
import sys

# PySide6's Linux wheels link FFmpeg against Debian's bzip2 name. Fedora-family
# systems ship the same library only as libbz2.so.1, so Qt cannot load its
# FFmpeg backend there and falls back to GStreamer, which may be missing or
# stall without an audio device. FFmpeg searches its own folder first
# (RUNPATH $ORIGIN), so a link there fixes it without changing the system.
EXPECTED = 'libbz2.so.1.0'
SYSTEM = 'libbz2.so.1'


def qt_library_folder():
    try:
        import PySide6
    except ImportError:
        return None
    return Path(PySide6.__file__).parent / 'Qt' / 'lib'


def _loads(name):
    try:
        ctypes.CDLL(name)
    except OSError:
        return False
    return True


def _loaded_path(name):
    """Path of a loaded shared library, read from this process's own mappings."""
    try:
        maps = Path('/proc/self/maps').read_text()
    except OSError:
        return None
    for line in maps.splitlines():
        fields = line.split(maxsplit=5)
        if len(fields) == 6 and Path(fields[5]).name.startswith(name) and Path(fields[5]).is_file():
            return Path(fields[5])
    return None


def system_bzip2():
    """The system bzip2 library path, or None when the system has none."""
    if not _loads(SYSTEM):
        return None
    loaded = _loaded_path(SYSTEM)
    if loaded is None:
        return None
    # Prefer the stable soname so a bzip2 update does not break the link.
    stable = loaded.parent / SYSTEM
    return stable if stable.exists() else loaded


def ensure_ffmpeg_libraries(folder=None, *, platform=None):
    """Give Qt's FFmpeg the bzip2 name it expects; return the link made, if any.

    Runs before Qt loads its media backend. Does nothing outside Linux, when
    the wheel has no FFmpeg, or when the name already resolves. Failures such
    as a read-only environment leave Qt's own fallback in place.
    """
    if not (platform or sys.platform).startswith('linux'):
        return None
    folder = qt_library_folder() if folder is None else Path(folder)
    if folder is None or not any(folder.glob('libavformat.so.*')):
        return None
    link = folder / EXPECTED
    if link.exists():
        return None
    if not os.path.lexists(link) and _loads(EXPECTED):
        return None
    target = system_bzip2()
    if target is None:
        return None
    pending = folder / f'.{EXPECTED}.{os.getpid()}'
    try:
        if os.path.lexists(pending):
            pending.unlink()
        pending.symlink_to(target)
        os.replace(pending, link)
    except OSError:
        try:
            if os.path.lexists(pending):
                pending.unlink()
        except OSError:
            pass
        return None
    return link
