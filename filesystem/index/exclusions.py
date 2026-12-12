"""Traversal exclusions shared by discovery and incremental reconciliation."""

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
import sys
from pathlib import Path
from ..network import network_mount_roots


MACOS_ROOT = Path('/')
MACOS_DATA = Path('/System/Volumes/Data')


def scan_exclusions(root, database):
    """Keep the cache out of itself and omit macOS's duplicate Data traversal.

    Firmlinks expose Data's contents at ordinary paths under /. Unlike symlinks,
    they look like directories to lstat, so the scanner needs an explicit rule.
    Only a whole-filesystem scan applies this rule; explicit Data scopes remain
    usable. Other system volumes and external drives retain their coverage.
    """
    excluded = set()
    real_root = root.resolve()
    for path in (database.parent, database, database.with_suffix('.lock'),
                 Path(str(database) + '-wal'), Path(str(database) + '-shm')):
        try:
            excluded.add(root / path.resolve().relative_to(real_root))
        except ValueError:
            pass
    if sys.platform == 'darwin' and root == MACOS_ROOT:
        excluded.add(MACOS_DATA)
    for mount in network_mount_roots():
        # Mount metadata and the caller may use /var versus /private/var.
        # Compare both local root spellings without resolving a network mount.
        for local_root in (root.absolute(), real_root):
            try:
                excluded.add(root / mount.relative_to(local_root))
                break
            except ValueError:
                pass
    # An excluded directory already covers its descendants. Normalize once per
    # scan instead of repeatedly walking each entry's parents for cache files
    # and nested mounts that are already covered by a broader exclusion.
    return {path for path in excluded if not any(parent in excluded for parent in path.parents)}


def is_excluded(path, exclusions):
    """Whether ``path`` is an exclusion or lies beneath one.

    Scans call this for every entry, so compare normalized strings instead of
    building each ``path.parents`` object. ``normcase`` keeps Path equality's
    case rules (case-insensitive on Windows), and the separator boundary stops
    ``/a/bc`` from matching ``/a/b``.
    """
    text = None
    for excluded in exclusions:
        if text is None:
            text = os.path.normcase(str(path))
        prefix = os.path.normcase(str(excluded))
        if text == prefix or text.startswith(prefix if prefix.endswith(os.sep) else prefix + os.sep):
            return True
    return False
