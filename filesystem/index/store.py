"""Directory scan scheduling, validation, and durable per-folder checkpoints."""

# ----------------------------------------------------------------------------------------------------------------------
# AUTHORSHIP INFORMATION - THIS FILE BELONGS TO MARC-ANDRE VOYER HELPER FUNCTIONS CODEBASE

__author__ = 'Marc-André Voyer'
__copyright__ = 'Copyright (C) 2020-2026, Marc-André Voyer'
__license__ = "MIT License"
__maintainer__ = 'Marc-André Voyer'
__email__ = 'marcandre.voyer@gmail.com'
__status__ = 'Production'

# ----------------------------------------------------------------------------------------------------------------------

from contextlib import closing, contextmanager
import json
import os
from pathlib import Path
import sqlite3
import stat
import sys
from threading import RLock, local
from weakref import WeakSet
from time import time, perf_counter

from .scan import DirectoryScan
from .operation import ScanState
from .writer import WriterSession
from .snapshots import assemble_snapshot
from .seeding import seed_descendants
from .generations import checkpoint
from .metadata import Entry, Snapshot, fingerprint, entry_fingerprint
from .allocation import allocated_size
# Keep these long-standing imports available to existing consumers/instrumentation.
from .reader import SqlEntries, SqlDirectories, _entry
from ...runtime.operations import check_cancelled
from .order import _sort_key, _encode_sort_parts
from ..storage import cache_directory
from ..links import is_junction
from .totals import store_folder_stats
from .exclusions import scan_exclusions, is_excluded
from .schema import (ensure_folder, write_entries, delete_children, delete_entries, retire_generation,
                     collect_replaced, prune_replaced, note_scan_activity)


def directory_index_path():
    return cache_directory(create=False) / 'directory-index.sqlite3'


def _legacy_directory_index_path():
    if os.environ.get('COMMONUTILS_STORAGE_ROOT'):
        return None
    if sys.platform == 'darwin':
        recent = Path.home() / 'Library' / 'Caches' / 'commonUtils' / 'directory-index.sqlite3'
        if recent.is_file():
            return recent
        folder = Path.home() / 'Library' / 'Application Support'
    elif sys.platform == 'win32':
        folder = Path(os.environ.get('LOCALAPPDATA') or Path.home() / 'AppData' / 'Local')
    else:
        folder = Path(os.environ.get('XDG_DATA_HOME') or Path.home() / '.local' / 'share')
    return folder / 'commonUtils' / 'directory-index.sqlite3'


# A clear waiting for the writer asks the scan holding it to stop: in this
# process through a counter, in others through a marker beside the database
# naming the clearing process (ignored once that process is gone).
_clear_lock = RLock()
_clears = {}
_marker_checked = {}
_MARKER_INTERVAL = .25


def _clear_marker(database):
    database = Path(database)
    return database.with_name(database.name + '.clearing')


@contextmanager
def _requesting_clear(database):
    key = str(Path(database).absolute())
    marker = _clear_marker(database)
    with _clear_lock:
        _clears[key] = _clears.get(key, 0) + 1
    try:
        try:
            marker.write_text(str(os.getpid()))
        except OSError:
            pass  # Other processes' scans then finish before the clear starts.
        yield
    finally:
        with _clear_lock:
            _clears[key] -= 1
            if not _clears[key]:
                del _clears[key]
                marker.unlink(missing_ok=True)


def _clear_requested(database):
    key = str(Path(database).absolute())
    now = perf_counter()
    with _clear_lock:
        if _clears.get(key):
            return True
        checked, found = _marker_checked.get(key, (-_MARKER_INTERVAL, False))
        if now - checked < _MARKER_INTERVAL:
            return found
    found = _marker_alive(_clear_marker(database))
    with _clear_lock:
        _marker_checked[key] = (now, found)
    return found


def _windows_process_alive(pid):
    """Whether process ``pid`` runs on Windows, where ``os.kill(pid, 0)`` would end it."""
    import ctypes
    from ctypes import wintypes
    if not 0 < pid <= 0xFFFFFFFF:
        return False
    kernel32 = ctypes.WinDLL('kernel32', use_last_error=True)
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
    kernel32.GetExitCodeProcess.argtypes = (wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD))
    kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)
    handle = kernel32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not handle:
        return ctypes.get_last_error() == 5  # Access denied: it runs under another account.
    try:
        code = wintypes.DWORD()
        if not kernel32.GetExitCodeProcess(handle, ctypes.byref(code)):
            return True
        return code.value == 259  # STILL_ACTIVE
    finally:
        kernel32.CloseHandle(handle)


def _marker_alive(marker):
    try:
        pid = int(marker.read_text().strip())
    except (OSError, ValueError):
        return False
    if pid == os.getpid():
        return False  # Left by an earlier run of this process id; ours is counted above.
    if os.name == 'nt':
        return _windows_process_alive(pid)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


class DirectoryCache:
    """Persistent index with no entry-count or root-count cutoff.

    Completed generations stay available until a validated replacement is ready.
    Cancelled scans keep finished folders; interrupted folders restart on resume.
    Different windows/processes serialize writers, with cancellable lock waits.
    """
    def __init__(self, *, database=None):
        self.database = (Path(database) if database is not None else directory_index_path()).absolute()
        self._legacy_database = _legacy_directory_index_path() if database is None else None
        self._work_lock = RLock()
        self._holding = local()  # How deeply this thread holds the writer.
        self._state_lock = RLock()
        self._revision = 0
        self._invalidations = {}
        self._validated_roots = {}
        self._validated_times = {}
        self._session_checked = set()
        self._priority_folders = {}
        self._exclusion_checked = set()
        self._readers = WeakSet()
        self.active_operation: ScanState | None = None
        self.last_metrics = {}
        # Optional host-owned runner. Ordinary library callers remain synchronous.
        self.coordinator = None
        self.shared_activity = None
        self._shared_sources = {}

    def close(self):
        """Release this owner's read snapshots before removing its cache files."""
        for reader in tuple(self._readers):
            reader.close()
        self._readers.clear()

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()

    def invalidate(self, root=None):
        # Browser refresh runs on the GUI thread. Avoid waiting for a worker or DB.
        with self._state_lock:
            self._revision += 1
            self._invalidations[None if root is None else Path(root).absolute()] = self._revision

    def was_checked_this_session(self, root):
        """Cheap GUI-safe check; session state is shared by this cache's browsers."""
        with self._state_lock:
            return (self.database, Path(root).absolute()) in self._session_checked

    def shared_source(self, root):
        """Return the scan root followed by this view without touching SQLite."""
        with self._state_lock:
            return self._shared_sources.get(root, root)

    def follow_shared_source(self, root, source):
        """Retarget a view to the same generation as an existing shared scan."""
        with self._state_lock:
            self._shared_sources[root] = self._shared_sources.get(source, source)

    def shared_scan_completed(self, root, source):
        """Remember a completed shared scan before a browser reads its totals."""
        with self._state_lock:
            self._shared_sources[root] = source
            self._session_checked.add((self.database, root))

    def set_priority_folders(self, owner, paths=()):
        """Register open views without touching SQLite or waiting for its writer.

        Each owner replaces its request on navigation and removes it on close.
        Scanners consult the current requests between folders, never mid-folder.
        """
        paths = tuple(Path(path).absolute() for path in paths)
        with self._state_lock:
            if paths:
                self._priority_folders[owner] = paths
            else:
                self._priority_folders.pop(owner, None)

    def get(self, root, recursive=True, *, refresh=False, cancelled=lambda: False,
            report=lambda done, total, message: None, validate_files=True, reuse_for=0, retry_errors=True):
        """Run one explicit scan controller; cache session state outlives it."""
        return DirectoryScan(self).get(root, recursive, refresh=refresh, cancelled=self._yielding(cancelled),
                                       report=report, validate_files=validate_files,
                                       reuse_for=reuse_for, retry_errors=retry_errors)

    @property
    def _scan_state(self):
        state = self.active_operation
        if state is None:
            raise RuntimeError('Scan helpers require an active writer operation')
        return state

    @contextmanager
    def _operation_writer(self, cancelled, report=lambda done, total, message: None, *, excluded_paths=()):
        with self._writer(cancelled, report) as db:
            state = ScanState(excluded_paths=tuple(excluded_paths))
            self.active_operation = state
            self.last_metrics = state.metrics
            try:
                yield db
            finally:
                self.active_operation = None

    def _scan_blocked(self, folder):
        return self._scan_state.blocks(folder)

    @staticmethod
    def _block_scan_tree(db, generation, folder):
        text = str(folder)
        prefix = text.rstrip(os.sep)+os.sep
        upper = prefix[:-1]+chr(ord(os.sep)+1)
        db.execute('INSERT OR IGNORE INTO scan_blocked VALUES(?)', (text,))
        db.execute('INSERT OR IGNORE INTO scan_blocked SELECT path FROM folders '
                   'WHERE generation=? AND path>=? AND path<?', (generation,prefix,upper))

    def _next_priority_folder(self, db, generation, root, handled, visited):
        with self._state_lock:
            targets = tuple(path for paths in self._priority_folders.values() for path in paths)
        for target in targets:
            if is_excluded(target, self._scan_state.excluded_paths):
                continue
            if target in handled:
                continue
            if target != root and root not in target.parents:
                continue
            chain = [target]
            for ancestor in target.parents:
                if ancestor == root:
                    chain.append(root)
                    break
                if root not in ancestor.parents:
                    break
                chain.append(ancestor)
            # Missing ancestors must be discovered before the visible folder can
            # appear in the queue. Prioritize immediate contents, not its whole
            # subtree: once checked, normal discovery continues elsewhere.
            for folder in reversed(chain):
                if folder in visited or self._scan_blocked(folder):
                    continue
                if db.execute("SELECT 1 FROM folders WHERE generation=? AND path=? AND status='pending'",
                              (generation,str(folder))).fetchone():
                    return folder, folder == target
            handled.add(target)
        return None

    @contextmanager
    def _writer(self, cancelled, report=lambda done, total, message: None, *, yields_to_clear=True):
        """The writer lease; work holding it stops early when ``clear_all`` waits for it.

        Only work that already holds the lease yields: waiting work keeps
        waiting and runs on the emptied index afterwards.
        """
        held = [False]

        def stop():
            return cancelled() or (held[0] and yields_to_clear and _clear_requested(self.database))
        with WriterSession(self.database, self._work_lock, self._legacy_database).open(stop, report) as db:
            held[0] = True
            depth = getattr(self._holding, 'depth', 0)
            self._holding.depth = depth + (1 if yields_to_clear else 0)
            try:
                yield db
            finally:
                self._holding.depth = depth

    def _yielding(self, cancelled):
        """``cancelled``, also true while this thread holds the writer a clear is waiting for."""
        def stop():
            return cancelled() or (getattr(self._holding, 'depth', 0) > 0 and _clear_requested(self.database))
        return stop



    @staticmethod
    def _folder_identity(folder, root):
        info = folder.stat() if folder == root else folder.lstat()
        if stat.S_ISLNK(info.st_mode) or (sys.platform=='win32' and folder!=root and is_junction(folder)):
            raise OSError('Directory became a link during scanning')
        if not stat.S_ISDIR(info.st_mode):
            raise NotADirectoryError(folder)
        return json.dumps(fingerprint(info))

    def _mark_totals_changed(self, folder, root):
        from .operation import mark_totals_changed
        mark_totals_changed(self._scan_state, folder, root)

    def _publish_totals(self, db, generation, root, cancelled):
        started = perf_counter()
        try:
            if not db.execute('SELECT 1 FROM folder_totals WHERE generation=? LIMIT 1',(generation,)).fetchone():
                store_folder_stats(db,generation,root,cancelled)
            else:
                store_folder_stats(db,generation,root,cancelled,paths=self._scan_state.dirty_totals)
            self._scan_state.dirty_totals.clear()
        finally:
            self.last_metrics['aggregation_seconds'] += perf_counter()-started

    def _repair_exclusions(self, db, generation, root, cancelled, report):
        """Atomically remove previously cached excluded branches and fix ancestors.

        Indexed membership lookups keep subsequent calls cheap. Savepoint rollback
        prevents cancellation from publishing removed entries with stale totals.
        Other generations and existing SQLite readers retain their own membership.
        """
        affected = [path for path in self._scan_state.excluded_paths if db.execute(
            'SELECT 1 FROM generation_entries g JOIN entry_nodes n ON n.id=g.node_id '
            'WHERE g.generation=? AND g.parent_id=(SELECT id FROM folder_paths WHERE path=?) AND n.name=? '
            'UNION ALL SELECT 1 FROM folders WHERE generation=? AND path=? LIMIT 1',
            (generation, str(path.parent), path.name, generation, str(path))).fetchone()]
        if not affected:
            return
        report(0, 0, 'Removing duplicate or excluded cached branches')
        dirty_before = self._scan_state.dirty_totals.copy()
        db.execute('SAVEPOINT exclusion_repair')
        try:
            db.execute('CREATE TEMP TABLE IF NOT EXISTS exclusion_records(id INTEGER PRIMARY KEY)')
            db.execute('DELETE FROM exclusion_records')
            for path in affected:
                check_cancelled(cancelled)
                report(0, 0, f'Removing saved duplicate or excluded branch: {path}')
                prefix = str(path).rstrip(os.sep) + os.sep
                upper = prefix[:-1] + chr(ord(os.sep) + 1)
                db.execute('INSERT OR IGNORE INTO exclusion_records '
                           'SELECT record_id FROM generation_entries WHERE generation=? AND parent_id IN '
                           '(SELECT id FROM folder_paths WHERE path=? OR (path>=? AND path<?))',
                           (generation, str(path), prefix, upper))
                db.execute('INSERT OR IGNORE INTO exclusion_records '
                           'SELECT g.record_id FROM generation_entries g JOIN entry_nodes n ON n.id=g.node_id '
                           'WHERE g.generation=? AND g.parent_id=(SELECT id FROM folder_paths WHERE path=?) AND n.name=?',
                           (generation, str(path.parent), path.name))
                self._remove_tree(db, generation, str(path))
                db.execute('DELETE FROM generation_entries WHERE generation=? '
                           'AND parent_id=(SELECT id FROM folder_paths WHERE path=?) '
                           'AND node_id IN (SELECT id FROM entry_nodes WHERE parent_id='
                           '(SELECT id FROM folder_paths WHERE path=?) AND name=?)',
                           (generation, str(path.parent), str(path.parent), path.name))
                self._mark_totals_changed(path.parent, root)
            # Prune only touched, now-unreferenced metadata. Explicit Data scopes
            # may share these records and must retain them. No full-table vacuum.
            report(0, 0, 'Removing unused metadata from excluded branches')
            db.execute('CREATE TEMP TABLE IF NOT EXISTS exclusion_nodes(id INTEGER PRIMARY KEY)')
            db.execute('DELETE FROM exclusion_nodes')
            db.execute('INSERT OR IGNORE INTO exclusion_nodes SELECT node_id FROM entry_records '
                       'WHERE id IN (SELECT id FROM exclusion_records)')
            db.execute('DELETE FROM entry_records WHERE id IN (SELECT id FROM exclusion_records) '
                       'AND NOT EXISTS (SELECT 1 FROM generation_entries WHERE record_id=entry_records.id)')
            db.execute('DELETE FROM entry_nodes WHERE id IN (SELECT id FROM exclusion_nodes) '
                       'AND NOT EXISTS (SELECT 1 FROM entry_records WHERE node_id=entry_nodes.id)')
            db.execute('DELETE FROM exclusion_records')
            db.execute('DELETE FROM exclusion_nodes')
            report(0, 0, 'Recalculating saved sizes after exclusion cleanup')
            self._publish_totals(db, generation, root, cancelled)
            check_cancelled(cancelled)
            db.execute('RELEASE exclusion_repair')
        except BaseException:
            db.set_progress_handler(None, 0)
            # SQLite may already roll back the transaction when an interrupted
            # DELETE aborts. Preserve the original cancellation in that case.
            if db.in_transaction:
                db.execute('ROLLBACK TO exclusion_repair')
                db.execute('RELEASE exclusion_repair')
            self._scan_state.dirty_totals = dirty_before
            raise

    def _checkpoint(self, db, cancelled, *, force=False):
        self._scan_state.checkpoint_entries, self._scan_state.checkpoint_at = checkpoint(
            db, entries=self._scan_state.checkpoint_entries, saved_at=self._scan_state.checkpoint_at,
            metrics=self.last_metrics, cancelled=cancelled, force=force)

    def _validate(self, db, generation, root, cancelled, report, *, root_only=False, check_files=True):
        started = perf_counter()
        try:
            return self._validate_impl(db,generation,root,cancelled,report,root_only=root_only,check_files=check_files)
        finally:
            self.last_metrics['validation_seconds'] += perf_counter()-started

    def _validate_impl(self, db, generation, root, cancelled, report, *, root_only=False, check_files=True):
        from .operation import IndexWriterContext
        from .validation import validate
        context = IndexWriterContext(db, generation, self._scan_state)
        return validate(context, root, cancelled, report, folder_identity=self._folder_identity,
                        root_only=root_only, check_files=check_files)

    @staticmethod
    def _remove_tree(db, generation, folder):
        # A separator-aware prefix handles '%'/'_' in literal folder names safely.
        prefix = folder.rstrip(os.sep) + os.sep
        upper = prefix[:-1] + chr(ord(os.sep)+1)
        for table in ('entries', 'folders', 'errors', 'folder_totals', 'folder_checks'):
            # The parent has already reconciled its entries. Preserve a new file
            # or link at the old directory's path while deleting its old children.
            if table == 'entries':
                reconciling = db.execute("SELECT 1 FROM sqlite_temp_master WHERE name='reconcile_records'").fetchone()
                if not reconciling:
                    db.execute('CREATE TEMP TABLE IF NOT EXISTS replaced_records(id INTEGER PRIMARY KEY)')
                db.execute(f'INSERT OR IGNORE INTO {"reconcile_records" if reconciling else "replaced_records"} '
                           'SELECT g.record_id FROM generation_entries g JOIN folder_paths f ON f.id=g.parent_id '
                           'WHERE g.generation=? AND (f.path=? OR (f.path>=? AND f.path<?))',
                           (generation,folder,prefix,upper))
                delete_entries(db, generation, scope=folder)
            else:
                db.execute(f'DELETE FROM {table} WHERE generation=? AND path=?',(generation,folder))
                db.execute(f'DELETE FROM {table} WHERE generation=? AND path>=? AND path<?',
                           (generation,prefix,upper))

    def _prepare_folder_scan(self, db, generation, folder, *, checkpoint):
        """Replace immediate children, retaining reconciliation records when needed."""
        text = str(folder)
        parent_id = ensure_folder(db, folder)
        prefix = text.rstrip(os.sep)+os.sep
        upper = prefix[:-1]+chr(ord(os.sep)+1)
        db.execute('DELETE FROM errors WHERE generation=? AND path=?',(generation,text))
        db.execute('DELETE FROM errors WHERE generation=? AND path>=? AND path<? AND instr(substr(path,?),?)=0 '
                   'AND NOT EXISTS (SELECT 1 FROM folders f WHERE f.generation=errors.generation AND f.path=errors.path)',
                   (generation,prefix,upper,len(prefix)+1,os.sep))
        if not checkpoint:
            db.execute('INSERT OR IGNORE INTO reconcile_records SELECT record_id FROM generation_entries '
                       'WHERE generation=? AND parent_id=?', (generation,parent_id))
        else:
            # A resumed building generation replaces records only it links;
            # _scan_folder prunes them once the folder's new rows are written.
            collect_replaced(db, generation, parent_id)
        delete_children(db, generation, folder)
        return text, parent_id

    def _flush_scan_batch(self, db, generation, parent_id, entry_rows, folder_rows, cancelled):
        """Persist pending rows even during cancellation; restore SQL cancellation afterward."""
        if not entry_rows:
            return
        # A cancelled scan still saves its last bounded metadata batch.
        db.set_progress_handler(None,0)
        started = perf_counter()
        try:
            write_entries(db, generation, parent_id, entry_rows)
            db.executemany("INSERT INTO folders VALUES(?,?,?,'pending',NULL) ON CONFLICT(generation,path) "
                           "DO UPDATE SET status=CASE WHEN folders.identity=? AND folders.status='done' "
                           "THEN 'done' ELSE 'pending' END",folder_rows)
            self._scan_state.checkpoint_entries += len(entry_rows)
            entry_rows.clear();folder_rows.clear()
        finally:
            self.last_metrics['database_write_seconds'] += perf_counter()-started
            db.set_progress_handler(lambda:int(cancelled()),10000)

    def _save_progressive_totals(self, db, generation, root, cancelled, report):
        """Publish due aggregates and keep the existing adaptive checkpoint interval."""
        if not cancelled() and time() - self._scan_state.totals_last > self._scan_state.totals_interval:
            started = time()
            self._publish_totals(db,generation,root,cancelled)
            self._checkpoint(db,cancelled,force=True)
            self._scan_state.totals_last = time()
            self._scan_state.totals_interval = max(2, min(60, (self._scan_state.totals_last - started) * 20))
            report(0, 0, 'Saved progressive folder totals')

    def _scan_folder(self, db, generation, root, recursive, folder, cancelled, report, *, checkpoint=True):
        text, parent_id = self._prepare_folder_scan(db, generation, folder, checkpoint=checkpoint)
        seen = set()
        count = 0
        entry_rows, folder_rows = [], []
        try:
            before = self._folder_identity(folder, root)
            with os.scandir(folder) as children:
                for child in children:
                    check_cancelled(cancelled)
                    path = Path(child.path)
                    if is_excluded(path, self._scan_state.excluded_paths):
                        continue
                    try:
                        started = perf_counter()
                        # Windows DirEntry.stat omits file identity fields which
                        # lstat supplies during later checkpoint validation.
                        info = path.lstat() if os.name == 'nt' else child.stat(follow_symlinks=False)
                        self.last_metrics['metadata_seconds'] += perf_counter()-started
                        link = stat.S_ISLNK(info.st_mode) or (sys.platform=='win32' and is_junction(path))
                        directory = not link and stat.S_ISDIR(info.st_mode)
                        disk = 0 if directory or link else allocated_size(path, info)
                        identity = json.dumps(entry_fingerprint(path, info, disk))
                        entry_rows.append((path.name, path.name.casefold(), directory,
                                           0 if directory or link else info.st_size, info.st_mtime_ns,
                                           link, identity, _sort_key(path.name)[1:], disk))
                        if directory and recursive:
                            seen.add(str(path))
                            folder_rows.append((generation,str(path),text,identity))
                    except OSError as error:
                        db.execute('INSERT OR REPLACE INTO errors VALUES(?,?,?)', (generation, str(path), str(error)))
                    count += 1
                    self._scan_state.discovered_entries += 1
                    if count % 512 == 0:
                        self._flush_scan_batch(db, generation, parent_id, entry_rows, folder_rows, cancelled)
                        if checkpoint:
                            self._checkpoint(db,cancelled)
                    report(self._scan_state.discovered_entries, 0, f'Indexing {folder}')
            self._flush_scan_batch(db, generation, parent_id, entry_rows, folder_rows, cancelled)
            for (old,) in db.execute('SELECT path FROM folders WHERE generation=? AND parent=?', (generation, text)).fetchall():
                if old not in seen:
                    self._remove_tree(db, generation, old)
            # Changes during enumeration require another pass rather than publishing a stale folder.
            after = self._folder_identity(folder, root)
            db.execute('UPDATE folders SET status=?,identity=? WHERE generation=? AND path=?',
                       ('done' if before == after else 'pending', after, generation, text))
        except OSError as error:
            if db.execute("SELECT 1 FROM sqlite_temp_master WHERE name='scan_blocked'").fetchone():
                self._scan_state.blocked_folders.add(folder)
                self._block_scan_tree(db, generation, folder)
            db.execute('INSERT OR REPLACE INTO errors VALUES(?,?,?)', (generation, text, str(error)))
            db.execute("UPDATE folders SET status='error' WHERE generation=? AND path=?", (generation, text))
        finally:
            # Preserve partial metadata; the folder stays pending until enumeration finishes.
            self._flush_scan_batch(db, generation, parent_id, entry_rows, folder_rows, cancelled)
            self._mark_totals_changed(folder,root)
            if checkpoint:
                # Unchanged files are relinked by now; even a cancelled folder only
                # drops records no generation links, which resume writes again.
                db.set_progress_handler(None,0)
                try:
                    prune_replaced(db)
                    note_scan_activity(db, generation)
                finally:
                    db.set_progress_handler(lambda:int(cancelled()),10000)
                self._checkpoint(db,cancelled)
                self._save_progressive_totals(db, generation, root, cancelled, report)

    def _snapshot(self, db, generation, root, recursive, **options):
        return assemble_snapshot(self.database, self._readers, db, generation, root, recursive, **options)

    def _seed_descendants(self, db, generation, root, cancelled, report):
        return seed_descendants(db, generation, root, cancelled, report, excluded_paths=self._scan_state.excluded_paths)

    def reconcile_folder(self, root, *, changes=(), full=False, once=False, cancelled=lambda: False,
                         report=lambda done, total, message: None, recursive_initial=True):
        """Check visible contents; completed caches update atomically without tree-wide validation.

        With full=True, also check every saved descendant for explicit Refresh.
        With once=True, revisits reuse saved contents after this session's first
        finished attempt; notifications/explicit changes bypass that shortcut.
        Missing or interrupted indices retain the established resumable full scan.
        Existing readers keep their SQLite transaction while changed rows and parent
        aggregates are updated in the same generation, without copying the tree.
        """
        root = Path(root).absolute()
        changes = tuple(changes)
        cancelled = self._yielding(cancelled)
        if not recursive_initial and not full:
            # Navigation may request only visible contents. Never seed/copy a
            # whole cached subtree or resume its pending descendants here.
            snapshot = self.get(root, recursive=False, cancelled=cancelled, report=report)
            with self._state_lock:
                self._session_checked.add((self.database, root))
            return snapshot
        if once and not full and not changes and self.was_checked_this_session(root):
            snapshot = self.peek(root, cancelled=cancelled)
            if snapshot is not None:
                report(0, 0, 'Reusing saved index')
                return snapshot
        from .reconcile import reconcile_existing
        snapshot = reconcile_existing(self, root, changes, cancelled, report, full=full,
                                      allow_partial=not full and self.was_checked_this_session(root))
        if snapshot is None:
            snapshot = self.get(root, cancelled=cancelled, report=report, retry_errors=full)
        if snapshot.complete:
            with self._state_lock:
                self._session_checked.add((self.database, root))
        return snapshot

    def repair_cached_exclusions(self, root, *, cancelled=lambda: False,
                                 report=lambda done, total, message: None):
        """Repair saved excluded branches without resuming or validating a scan.

        Cache-first applications call this on their index worker before peek().
        Ordinary peek() remains read-only. Explicit scopes are retained in their
        own generations; a changed mount table triggers another exclusion check.
        """
        root = Path(root).absolute()
        cancelled = self._yielding(cancelled)
        exclusions = scan_exclusions(root, self.database)
        if not exclusions or not self.database.is_file():
            return
        key = root, frozenset(exclusions)
        with self._state_lock:
            if key in self._exclusion_checked:
                return
        with self._operation_writer(cancelled, report, excluded_paths=exclusions) as db:
            rows = db.execute('SELECT completed,building FROM roots WHERE root=?', (str(root),)).fetchall()
            for generation in {value for row in rows for value in row if value is not None}:
                check_cancelled(cancelled)
                self._repair_exclusions(db, generation, root, cancelled, report)
            db.commit()
        with self._state_lock:
            self._exclusion_checked.add(key)

    def peek(self, root, recursive=True, *, partial=True, cancelled=lambda: False):
        """Read cached data immediately, without locks, validation or filesystem scan.

        Call on a worker. Saved metadata is explicitly stale until get() validates it.
        Disconnected roots can still be read here without deleting their records.
        """
        check_cancelled(cancelled)
        if not self.database.is_file():
            return None
        root = Path(root).absolute()
        db = sqlite3.connect(f'{self.database.as_uri()}?mode=ro', uri=True, check_same_thread=False)
        try:
            db.execute('BEGIN')
            with self._state_lock:
                source = self._shared_sources.get(root, root)
            row = db.execute('SELECT root,completed,building FROM roots WHERE root=? AND recursive=?', (str(source), recursive)).fetchone()
            if source != root and (row is None or not (row[1] or row[2])):
                row = db.execute('SELECT root,completed,building FROM roots WHERE root=? AND recursive=?', (str(root), recursive)).fetchone()
            if row is None and not recursive:
                row = db.execute('SELECT root,completed,building FROM roots WHERE root=? AND recursive=1', (str(root),)).fetchone()
            if (row is None or not (row[1] or row[2])) and recursive:
                ancestors = tuple(str(path) for path in root.parents)
                if ancestors:
                    row = db.execute('SELECT root,completed,building FROM roots WHERE recursive=1 AND root IN (' +
                                     ','.join('?' for _ in ancestors) + ') AND (completed IS NOT NULL OR building IS NOT NULL) '
                                     'ORDER BY length(root) DESC LIMIT 1', ancestors).fetchone()
                if row is None:
                    row = db.execute('SELECT root,completed,building FROM roots WHERE root=? AND recursive=0', (str(root),)).fetchone()
            if row is None or not (row[1] or row[2] and partial):
                db.close()
                return None
            generation = row[2] if partial and row[2] else row[1]
            scope = root if row[0] != str(root) else None
            snapshot = self._snapshot(db, generation, root, recursive, complete=generation == row[1],
                                      metadata_checked=False, reader=db, scope=scope, parent=root if not recursive else None)
            return snapshot  # Snapshot owns this read transaction, including its lifetime.
        except BaseException:
            db.close()
            raise

    def index_issues(self, root, *, limit=500, cancelled=lambda: False):
        """Read scoped diagnostic rows without scanning files or taking a writer lock.

        Query on a worker. Counts cover all recorded issues; returned paths are
        bounded to limit. Pending checkpoints distinguish unfinished enumeration
        from folders requiring verification, while recorded errors retain details.
        """
        if limit < 1:
            raise ValueError('limit must be positive')
        root = Path(root).absolute()
        empty = {'rows': (), 'counts': {}, 'total': 0, 'partial': False}
        if not self.database.is_file():
            return empty
        with closing(sqlite3.connect(f'{self.database.as_uri()}?mode=ro', uri=True)) as db:
            db.set_progress_handler(lambda: int(cancelled()), 1000)
            check_cancelled(cancelled)
            db.execute('BEGIN')
            ancestors = (str(root),) + tuple(str(path) for path in root.parents)
            row = db.execute('SELECT completed,building FROM roots WHERE recursive=1 AND root IN (' +
                             ','.join('?' for _ in ancestors) + ') AND (completed IS NOT NULL OR building IS NOT NULL) '
                             'ORDER BY length(root) DESC LIMIT 1', ancestors).fetchone()
            if row is None:
                return empty
            generation = row[1] or row[0]
            prefix = str(root).rstrip(os.sep) + os.sep
            upper = prefix[:-1] + chr(ord(os.sep) + 1)
            query = ("SELECT path,'Scan error' AS kind,error AS reason FROM errors "
                     "WHERE generation=? AND (path=? OR (path>=? AND path<?)) UNION ALL "
                     "SELECT f.path,CASE WHEN f.identity IS NULL THEN 'Not fully scanned' ELSE 'Needs recheck' END,"
                     "CASE WHEN f.identity IS NULL THEN 'New or interrupted folder; enumeration unfinished' "
                     "ELSE 'Folder changed during scanning or metadata verification did not finish' END "
                     "FROM folders f WHERE f.generation=? AND f.status!='done' "
                     "AND (f.path=? OR (f.path>=? AND f.path<?)) "
                     "AND NOT EXISTS (SELECT 1 FROM errors e WHERE e.generation=f.generation AND e.path=f.path)")
            params = (generation, str(root), prefix, upper) * 2
            counts = dict(db.execute('SELECT kind,count(*) FROM (' + query + ') GROUP BY kind', params))
            rows = tuple((Path(path), kind, reason) for path, kind, reason in db.execute(
                'SELECT * FROM (' + query + ") ORDER BY CASE kind WHEN 'Scan error' THEN 0 ELSE 1 END,path LIMIT ?", params + (limit,)))
            check_cancelled(cancelled)
            return {'rows': rows, 'counts': counts, 'total': sum(counts.values()), 'partial': row[1] is not None}

    def status(self, root, recursive=True):
        """Read saved work for cancellation UI; does not create an index file."""
        if not self.database.exists():
            return None
        with closing(sqlite3.connect(f'{self.database.as_uri()}?mode=ro', uri=True)) as db:
            db.execute('BEGIN')
            row = db.execute('SELECT building FROM roots WHERE root=? AND recursive=?',
                             (str(Path(root).absolute()), recursive)).fetchone()
            if not row or not row[0]:
                return None
            generation = row[0]
            done, pending = db.execute("SELECT coalesce(sum(status='done'),0),coalesce(sum(status!='done'),0) FROM folders WHERE generation=?", (generation,)).fetchone()
            table = 'generation_entries' if db.execute('PRAGMA user_version').fetchone()[0] >= 3 else 'entries'
            entries = db.execute(f'SELECT count(*) FROM {table} WHERE generation=?', (generation,)).fetchone()[0]
            return {'folders_done': done, 'folders_remaining': pending, 'entries': entries}

    def roots(self):
        """Every saved root folder, read without the writer lock."""
        if not self.database.exists():
            return []
        try:
            connection = sqlite3.connect(f'file:{self.database}?mode=ro', uri=True, timeout=2)
            try:
                return sorted({row[0] for row in connection.execute('SELECT root FROM roots')})
            finally:
                connection.close()
        except sqlite3.Error:
            return []

    def forget(self, roots, *, cancelled=lambda: False):
        """Remove exactly these saved roots; enclosing and nested roots stay.

        ``clear`` also drops roots above or below a folder, because their
        saved trees overlap it. Forgetting a folder that no longer exists
        must not cost the index of the disk or home folder that held it.
        """
        wanted = {str(Path(root).absolute()) for root in roots}
        if not wanted or not self.database.exists():
            return 0
        removed = 0
        with self._writer(cancelled) as db:
            for text, recursive, completed, building in db.execute('SELECT * FROM roots').fetchall():
                check_cancelled(cancelled)
                if text not in wanted:
                    continue
                db.execute('DELETE FROM roots WHERE root=? AND recursive=?', (text, recursive))
                for generation in (completed, building):
                    # A nested root can share its parent's scan: keep a scan
                    # another root still reads.
                    if generation and not db.execute(
                            'SELECT 1 FROM roots WHERE completed=? OR building=? LIMIT 1',
                            (generation, generation)).fetchone():
                        retire_generation(db, generation)
                removed += 1
            check_cancelled(cancelled)
            if not db.execute('SELECT 1 FROM generation_entries LIMIT 1').fetchone():
                db.execute('DELETE FROM entry_nodes')
                db.execute('DELETE FROM folder_paths')
            db.commit()
            with self._state_lock:
                self._session_checked.clear()
                self._exclusion_checked.clear()
        return removed

    def prune(self, *, stale_after=7 * 86400, cancelled=lambda: False,
              report=lambda done, total, message: None):
        """Cull saved data nothing can use again; return counts of what went.

        Forgets roots whose folder no longer exists while its parent does (only
        a missing path counts, never a permission error or an unmounted volume),
        retires building scans no root resumes or with no progress for
        ``stale_after`` seconds (a root left with no scan goes too), then
        removes metadata no generation links. Completed generations of existing roots are kept.
        Batches commit as they go, so a cancelled prune keeps its progress.
        """
        from .schema import prune_unreferenced
        result = dict(roots=0, scans=0, records=0, nodes=0)
        if not self.database.exists():
            return result
        missing = []
        for root in self.roots():
            check_cancelled(cancelled)
            try:
                os.lstat(root)
            except FileNotFoundError:
                # An unmounted volume or share hides its parents too: keep those
                # roots for when it returns. A deleted folder leaves its parent.
                if os.path.isdir(os.path.dirname(root.rstrip(os.sep)) or os.sep):
                    missing.append(root)
            except OSError:
                pass
        if missing:
            report(0, 0, 'Forgetting saved folders that no longer exist')
            result['roots'] = self.forget(missing, cancelled=cancelled)
        cutoff = time() - stale_after
        with self._writer(cancelled, report) as db:
            for root, recursive, building in db.execute(
                    'SELECT root,recursive,building FROM roots WHERE building IS NOT NULL').fetchall():
                # Scans saved by earlier versions carry only progressive totals, if that.
                progress = db.execute(
                    'SELECT max(coalesce((SELECT updated FROM scan_activity WHERE generation=?),0),'
                    'coalesce((SELECT max(scanned_at) FROM folder_totals WHERE generation=?),0))',
                    (building, building)).fetchone()[0]
                if progress < cutoff:
                    db.execute('UPDATE roots SET building=NULL WHERE root=? AND recursive=?', (root, recursive))
            # A root whose only scan was abandoned holds nothing; its next visit starts afresh.
            db.execute('DELETE FROM roots WHERE completed IS NULL AND building IS NULL')
            for (generation,) in db.execute(
                    'SELECT id FROM scans WHERE id NOT IN (SELECT completed FROM roots WHERE completed IS NOT NULL) '
                    'AND id NOT IN (SELECT building FROM roots WHERE building IS NOT NULL)').fetchall():
                check_cancelled(cancelled)
                retire_generation(db, generation)
                result['scans'] += 1
            db.commit()
            report(0, 0, 'Removing saved metadata no folder uses')
            result['records'], result['nodes'] = prune_unreferenced(db, self._yielding(cancelled))
            with self._state_lock:
                self._session_checked.clear()
        return result

    # Every table that holds index data. Tables not listed are kept.
    _CLEAR_ORDER = ('scan_activity', 'folder_checks', 'folder_totals', 'errors', 'folders', 'generation_entries',
                    'entry_allocations', 'entry_records', 'entry_nodes', 'folder_paths',
                    'legacy_entries', 'entries', 'scans', 'roots')

    def clear_all(self, *, report=lambda done, total: None):
        """Remove every saved index quickly, reporting progress in steps.

        The file stays in place: the indexer and open views may still hold it,
        and replacing an open SQLite file can lose writes (Windows refuses
        outright). SQLite's own reset empties it instead, in time that does not
        grow with its size, and other connections see the new, empty schema.
        If another reader blocks the reset, every table is emptied in one
        transaction (slower on a large index). Not cancellable: it finishes
        or, if the process stops, rolls back. Existing displayed snapshots
        remain readable.
        """
        if not self.database.exists():
            return
        with _requesting_clear(self.database), self._writer(lambda: False, yields_to_clear=False) as db:
            if db.in_transaction:
                db.commit()
            report(0, 2)
            if not self._reset(db):
                self._empty_tables(db)
            report(1, 2)
            from .schema import initialize_schema
            initialize_schema(db)
            db.commit()
            with self._state_lock:
                self._session_checked.clear()
                self._exclusion_checked.clear()
            try:
                # Give the space back; readers elsewhere may postpone this to a later time.
                db.execute('PRAGMA wal_checkpoint(TRUNCATE)')
            except sqlite3.OperationalError:
                pass
            report(2, 2)

    @staticmethod
    def _reset(db):
        """Empty the whole database file through SQLite; False if it could not."""
        option = getattr(sqlite3, 'SQLITE_DBCONFIG_RESET_DATABASE', None)
        if option is None or not hasattr(db, 'setconfig'):
            return False
        db.setconfig(option, True)
        try:
            db.execute('VACUUM')
            return True
        except sqlite3.OperationalError:
            return False
        finally:
            db.setconfig(option, False)

    def _empty_tables(self, db):
        # Only changeable outside a transaction; every row goes, so nothing dangles.
        db.execute('PRAGMA foreign_keys=OFF')
        try:
            db.execute('BEGIN IMMEDIATE')
            tables = {name for (name,) in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            for table in self._CLEAR_ORDER:
                if table in tables:
                    db.execute(f'DELETE FROM "{table}"')
            db.commit()
        finally:
            if db.in_transaction:
                db.rollback()
            db.execute('PRAGMA foreign_keys=ON')
        try:
            db.execute('VACUUM')
        except sqlite3.OperationalError:
            pass

    def clear(self, root=None, *, cancelled=lambda: False):
        """Remove saved completed/partial indices; existing displayed snapshots remain readable."""
        if not self.database.exists():
            return
        if root is None:
            return self.clear_all()
        with self._writer(cancelled) as db:
            for text, recursive, completed, building in db.execute('SELECT * FROM roots').fetchall():
                check_cancelled(cancelled)
                path = Path(text)
                target = Path(root).absolute() if root is not None else None
                if target is None or path == target or path in target.parents or target in path.parents:
                    db.execute('DELETE FROM roots WHERE root=? AND recursive=?', (text, recursive))
                    for generation in (completed, building):
                        if generation:
                            retire_generation(db, generation)
            check_cancelled(cancelled)
            if not db.execute('SELECT 1 FROM generation_entries LIMIT 1').fetchone():
                db.execute('DELETE FROM entry_nodes')
                db.execute('DELETE FROM folder_paths')
            db.commit()
            with self._state_lock:
                self._session_checked.clear()
                self._exclusion_checked.clear()
