"""Filtered filesystem traversal without following directory links.

Unlike Directory.list_files(), this scanner does not resolve registered file types.
max_depth=0 means unlimited; max_depth=1 includes immediate subfolder contents.
Cancellation raises OperationCancelled.
"""

# ----------------------------------------------------------------------------------------------------------------------
# AUTHORSHIP INFORMATION - THIS FILE BELONGS TO MARC-ANDRE VOYER HELPER FUNCTIONS CODEBASE

__author__ = 'Marc-André Voyer'
__copyright__ = 'Copyright (C) 2020-2026, Marc-André Voyer'
__license__ = "MIT License"
__maintainer__ = 'Marc-André Voyer'
__email__ = 'marcandre.voyer@gmail.com'
__status__ = 'Production'

# ----------------------------------------------------------------------------------------------------------------------

from pathlib import Path
import fnmatch
import os
import re
from .names import is_hidden_entry
from ..runtime.operations import OperationCancelled
from ..search.names import natural_name_parts


def natural_path_key(path):
    return natural_name_parts(str(path))


def scan_directory(directory, *, mask='*', files=True, folders=False, hidden=False,
                   recursive=False, max_depth=0, regex=False, match_case=False,
                   cancelled=lambda: False, include_stat=False):
    """List sorted paths, or (path, lstat) pairs when include_stat is true.

    Directory symlinks are never followed. A max_depth of zero means unlimited.
    """
    root = Path(directory).resolve(strict=True)
    if not root.is_dir():
        raise NotADirectoryError(str(root))
    pattern = re.compile(mask, 0 if match_case else re.IGNORECASE) if regex else None
    matches = []
    stack = [(root, 0)]
    while stack:
        if cancelled():
            raise OperationCancelled('Folder scan cancelled')
        parent, depth = stack.pop()
        with os.scandir(parent) as iterator:
            for entry in iterator:
                if cancelled():
                    raise OperationCancelled('Folder scan cancelled')
                info = None
                if not hidden:
                    if entry.name.startswith('.'):
                        continue
                    info = entry.stat(follow_symlinks=False)
                    if is_hidden_entry(entry.name, info):
                        continue
                directory = entry.is_dir(follow_symlinks=False)
                accepted = bool(pattern.search(entry.name)) if pattern else fnmatch.fnmatchcase(
                    entry.name if match_case else entry.name.casefold(), mask if match_case else mask.casefold())
                if accepted and ((directory and folders) or (not directory and files)):
                    path = Path(entry.path)
                    matches.append((path, info or entry.stat(follow_symlinks=False)) if include_stat else path)
                if recursive and directory and (not max_depth or depth < max_depth):
                    stack.append((Path(entry.path), depth + 1))
    return sorted(matches, key=(lambda item: natural_path_key(item[0])) if include_stat else natural_path_key)
