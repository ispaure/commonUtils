"""Read JPEG metadata and publish comment changes without partial file writes."""

# ----------------------------------------------------------------------------------------------------------------------
# AUTHORSHIP INFORMATION - THIS FILE BELONGS TO MARC-ANDRE VOYER HELPER FUNCTIONS CODEBASE

__author__ = 'Marc-André Voyer'
__copyright__ = 'Copyright (C) 2020-2026, Marc-André Voyer'
__license__ = "MIT License"
__maintainer__ = 'Marc-André Voyer'
__email__ = 'marcandre.voyer@gmail.com'
__status__ = 'Production'

# ----------------------------------------------------------------------------------------------------------------------

from io import BytesIO
from pathlib import Path


from ...filesystem.traversal import scan_directory
from ...filesystem.local_access import check_local_path
from ...persistence import atomic_write_bytes
from ...runtime.operations import BatchResult, OperationCancelled, run_batch

COMMENTS_TAG_ADDRESS = 40092


def jpg_batch_set_exif_comments(target_dir, recursive, comments):
    """Set Windows EXIF comments on regular JPEG files."""
    check_local_path(target_dir, recursive=recursive)
    for path in scan_directory(target_dir, recursive=recursive):
        if not path.is_symlink() and path.suffix.lower() in ('.jpg', '.jpeg'):
            jpg_set_exif_comments(path, comments)


def jpg_set_exif_comments(jpg_file, comments):
    """Return whether a comment changed; retain a recovery copy before publication."""
    import piexif

    path = Path(jpg_file)
    check_local_path(path)
    if path.is_symlink():
        raise ValueError('JPEG metadata edits cannot replace symbolic links.')
    original = path.read_bytes()
    metadata = piexif.load(original)
    encoded = comments.encode('utf-16-le') + b'\0\0'
    if bytes(metadata['0th'].get(COMMENTS_TAG_ADDRESS, ())) == encoded:
        return False
    metadata['0th'][COMMENTS_TAG_ADDRESS] = tuple(encoded)
    output = BytesIO()
    piexif.insert(piexif.dump(metadata), original, output)
    content = output.getvalue()
    piexif.load(content)  # Validate the staged metadata before touching the source.

    def unchanged():
        if path.is_symlink() or path.read_bytes() != original:
            raise RuntimeError(f'JPEG changed during metadata editing: {path}')

    backup = path.with_name(path.name + '.before-comments')
    check_local_path(backup)
    if not backup.exists():
        atomic_write_bytes(backup, original, overwrite=False)
    atomic_write_bytes(path, content, validate=unchanged)
    return True


def set_jpg_exif_comments_batch(target_dir, recursive, comments, *,
                                report=lambda done, total, message: None, cancelled=lambda: False):
    """Return per-file results and whether each completed JPEG changed."""
    check_local_path(target_dir, recursive=recursive)
    report(0, 0, 'Scanning for JPEGs…')
    try:
        paths = scan_directory(target_dir, recursive=recursive, cancelled=cancelled)
    except OperationCancelled:
        return BatchResult(cancelled=True), {}
    paths = [path for path in paths if path.suffix.lower() in ('.jpg', '.jpeg') and not path.is_symlink()]
    changed = {}

    def set_comment(path):
        changed[path] = jpg_set_exif_comments(path, comments)

    return run_batch(paths, set_comment, progress=report, cancelled=cancelled), changed
