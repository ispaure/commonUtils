"""Unified-diff hunk headers (``@@ -old,count +new,count @@``); patch policy stays with callers."""

# ----------------------------------------------------------------------------------------------------------------------
# AUTHORSHIP INFORMATION - THIS FILE BELONGS TO MARC-ANDRE VOYER HELPER FUNCTIONS CODEBASE

__author__ = 'Marc-André Voyer'
__copyright__ = 'Copyright (C) 2020-2026, Marc-André Voyer'
__license__ = "MIT License"
__maintainer__ = 'Marc-André Voyer'
__email__ = 'marcandre.voyer@gmail.com'
__status__ = 'Production'

# ----------------------------------------------------------------------------------------------------------------------

from dataclasses import dataclass
import re

# Multi-line, so it also finds headers at line starts inside a whole patch with finditer().
HUNK_HEADER = re.compile(r'^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@', re.M)


@dataclass(frozen=True)
class HunkHeader:
    old_start: int
    old_count: int
    new_start: int
    new_count: int


def hunk_header(match):
    """Convert a ``HUNK_HEADER`` match; an omitted count means one line, as in diff(1)."""
    return HunkHeader(int(match[1]), int(match[2] or 1), int(match[3]), int(match[4] or 1))


def parse_hunk_header(line):
    """Return the ``HunkHeader`` that starts ``line``, or ``None``. Text after the closing ``@@`` is ignored."""
    match = HUNK_HEADER.match(line)
    return None if match is None else hunk_header(match)


def iter_hunk_headers(patch):
    """Yield each hunk header found at a line start in ``patch``, in order."""
    return (hunk_header(match) for match in HUNK_HEADER.finditer(patch))
