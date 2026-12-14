"""Atomic byte publication; format validation and overwrite policy stay with callers."""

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
from pathlib import Path
import stat
import time
from tempfile import NamedTemporaryFile
from uuid import uuid4


def promote_path(staged, destination):
    """Publish a staged file/tree, keeping the old path as a recovery copy.

    Stage on the destination filesystem. If promotion fails, restore the old
    path before raising unless another writer occupies it. In that case retain
    the recovery copy and report its path. Return the recovery path on success,
    or None for a new install. Every move rejects an occupied target.
    Callers validate the staged contents before invoking this function.
    """
    staged, destination = Path(staged), Path(destination)
    from .publication import rename_exclusive
    source, target = staged.resolve(), destination.resolve()
    if source == target or source in target.parents or target in source.parents:
        raise ValueError('Staged and destination paths cannot overlap')
    if staged.is_symlink() or destination.is_symlink():
        raise ValueError('Refusing to replace a symbolic link')
    from ..filesystem.links import is_junction
    if is_junction(staged) or is_junction(destination):
        raise ValueError('Refusing to replace a junction')
    if not staged.exists():
        raise FileNotFoundError(staged)
    backup = None
    if destination.exists():
        backup = destination.with_name(f'{destination.name}.previous-{uuid4().hex}')
        rename_exclusive(destination, backup)
    try:
        rename_exclusive(staged, destination)
    except BaseException:
        if backup is not None:
            try:
                rename_exclusive(backup, destination)
            except OSError as error:
                raise OSError(f'Installation promotion failed and the original could not be restored. '
                              f'Recovery copy retained at {backup}') from error
        raise
    return backup


WINDOWS_SHARING_ERRORS = (5, 32, 33)


def retry_sharing_violations(operation, *, timeout, before_retry=None, windows=None):
    """Run ``operation``, retrying Windows access/sharing violations until ``timeout`` seconds pass.

    Antivirus, indexing or sync tools can briefly hold a file that was just written. Only
    ``winerror`` 5, 32 and 33 are retried, and only on Windows (``windows`` overrides detection for
    tests). ``before_retry`` runs after each wait and before the next attempt, so callers can
    revalidate a destination or honour cancellation. Returns the operation's result; the last error
    propagates once the deadline passes.
    """
    if timeout < 0:
        raise ValueError('Replacement timeout cannot be negative.')
    windows = os.name == 'nt' if windows is None else windows
    deadline = time.monotonic() + timeout
    while True:
        try:
            return operation()
        except OSError as error:
            if (not windows or getattr(error, 'winerror', None) not in WINDOWS_SHARING_ERRORS
                    or time.monotonic() >= deadline):
                raise
            time.sleep(.02)
            if before_retry is not None:
                before_retry()


def atomic_write_bytes(path, content, *, validate=None, overwrite=True,
                       file_mode=None, replace_timeout=0):
    """Validate before staging and publication, preserve mode, clean failed staging.

    file_mode explicitly overrides permission preservation (for example 0o600).
    replace_timeout opts into bounded retries of Windows sharing/access errors.
    No path resolution, encoding, size limit, or symlink policy is imposed here.
    overwrite=False uses atomic no-replace publication to reject a racing file.
    """
    if replace_timeout < 0:
        raise ValueError('Replacement timeout cannot be negative.')
    from .publication import save_transaction, rename_exclusive
    from ..filesystem.local_access import check_local_path
    requested_validate = validate
    def validate():
        check_local_path(path)
        if requested_validate:
            requested_validate()
    from ..filesystem.native_paths import native_path
    requested_path = Path(path)
    path = native_path(requested_path)
    mode = file_mode if file_mode is not None else (stat.S_IMODE(path.stat().st_mode) if path.exists() else None)
    staged = None
    def stage():
        nonlocal staged
        with NamedTemporaryFile(dir=path.parent, delete=False) as stream:
            staged = Path(stream.name)
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        if mode is not None:
            staged.chmod(mode)
    def verify():
        if staged.read_bytes() != content:
            raise OSError('Staged content verification failed.')
    def publish():
        if overwrite:
            # A reader can release the sharing lock after another writer
            # changed the destination. Never retry publication against the
            # validation performed before that wait.
            retry_sharing_violations(lambda: os.replace(staged, path), timeout=replace_timeout,
                                     before_retry=validate)
        else:
            rename_exclusive(staged, path)
    def cleanup():
        if staged is not None:
            staged.unlink(missing_ok=True)
    save_transaction(stage=stage, verify=verify, validate=validate or (lambda: None),
                     publish=publish, cleanup=cleanup)
    return requested_path


def atomic_write_json(path, payload, *, ensure_ascii=False, allow_nan=False,
                      max_bytes=None, durable_directory=False):
    """Serialize and publish JSON; schemas, bounds and directory policy are explicit."""
    import json
    content = json.dumps(payload, ensure_ascii=ensure_ascii, allow_nan=allow_nan).encode('utf-8')
    if max_bytes is not None and len(content) > max_bytes:
        raise ValueError(f'JSON payload exceeds {max_bytes} bytes.')
    path = atomic_write_bytes(path, content)
    if durable_directory and os.name != 'nt':
        descriptor = os.open(path.parent, os.O_RDONLY)
        try:
            os.fsync(descriptor)
        finally:
            os.close(descriptor)
    return path
