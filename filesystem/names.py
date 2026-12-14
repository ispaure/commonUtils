"""Portable single-filename validation and sanitizing, applying Windows rules on every platform."""

# ----------------------------------------------------------------------------------------------------------------------
# AUTHORSHIP INFORMATION - THIS FILE BELONGS TO MARC-ANDRE VOYER HELPER FUNCTIONS CODEBASE

__author__ = 'Marc-André Voyer'
__copyright__ = 'Copyright (C) 2020-2026, Marc-André Voyer'
__license__ = "MIT License"
__maintainer__ = 'Marc-André Voyer'
__email__ = 'marcandre.voyer@gmail.com'
__status__ = 'Production'

# ----------------------------------------------------------------------------------------------------------------------

import os
import stat
import unicodedata

# Device names Windows reserves in any folder, with or without an extension (the set ntpath.isreserved uses).
WINDOWS_RESERVED_NAMES = frozenset({'CON', 'PRN', 'AUX', 'NUL', 'CONIN$', 'CONOUT$',
                                    *(f'{prefix}{digit}' for prefix in ('COM', 'LPT')
                                      for digit in '123456789¹²³')})
WINDOWS_FORBIDDEN_CHARACTERS = '<>:"/\\|?*'
MAX_NAME_BYTES = 255


def is_windows_reserved_name(name):
    """Return whether Windows treats ``name`` as a device (``CON``, ``nul.txt``, ``COM1 .log`` …)."""
    return name.partition('.')[0].rstrip(' ').upper() in WINDOWS_RESERVED_NAMES


def filename_error(name):
    """Return why ``name`` is not a portable single filename, or ``''`` when it is.

    Rejects empty, ``.`` and ``..``; path separators, control characters and characters Windows forbids;
    a trailing space or dot; Windows device names; and names over 255 encoded bytes.
    """
    if not name or name in ('.', '..'):
        return 'Name is empty or reserved'
    if any(ord(char) < 32 or char in WINDOWS_FORBIDDEN_CHARACTERS for char in name):
        return 'Name contains a path separator or a character unsupported on Windows'
    if name.endswith((' ', '.')):
        return 'Names cannot end with a space or dot'
    if is_windows_reserved_name(name):
        return 'Name is a reserved Windows device name'
    if len(os.fsencode(name)) > MAX_NAME_BYTES:
        return 'Name exceeds 255 encoded bytes'
    return ''


def sanitize_filename(name, *, fallback='file', replacement='_', max_bytes=MAX_NAME_BYTES):
    """Turn arbitrary text (a title, a remote label) into a portable single filename.

    Characters Windows forbids and Unicode control/format characters become ``replacement``; surrounding
    spaces and dots are stripped; a Windows device name gets a leading underscore; the result is cut to
    ``max_bytes`` UTF-8 bytes without splitting a character. An empty result becomes ``fallback``.
    Callers apply any Unicode normalization first.
    """
    text = ''.join(replacement if char in WINDOWS_FORBIDDEN_CHARACTERS or unicodedata.category(char).startswith('C')
                   else char for char in str(name))
    text = text.strip(' .') or fallback
    if is_windows_reserved_name(text):
        text = '_' + text
    return text.encode('utf-8')[:max_bytes].decode('utf-8', errors='ignore').rstrip(' .') or fallback


def is_hidden_entry(name, info):
    """Return whether a directory entry is hidden: a leading dot, the Windows hidden attribute or macOS ``UF_HIDDEN``.

    ``info`` is the entry's ``os.stat_result`` (normally from ``lstat``/``DirEntry.stat(follow_symlinks=False)``).
    """
    return (name.startswith('.')
            or bool(getattr(info, 'st_file_attributes', 0) & getattr(stat, 'FILE_ATTRIBUTE_HIDDEN', 0))
            or bool(getattr(info, 'st_flags', 0) & getattr(stat, 'UF_HIDDEN', 0)))
