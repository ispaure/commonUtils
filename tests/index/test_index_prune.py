"""Saved metadata for deleted files, vanished roots and abandoned scans is culled."""

# ----------------------------------------------------------------------------------------------------------------------
# AUTHORSHIP INFORMATION - THIS FILE BELONGS TO MARC-ANDRE VOYER HELPER FUNCTIONS CODEBASE

__author__ = 'Marc-André Voyer'
__copyright__ = 'Copyright (C) 2020-2026, Marc-André Voyer'
__license__ = "MIT License"
__maintainer__ = 'Marc-André Voyer'
__email__ = 'marcandre.voyer@gmail.com'
__status__ = 'Production'

# ----------------------------------------------------------------------------------------------------------------------

from commonUtils.testing.stages import TestStage

TEST_STAGE = TestStage.REGRESSION
from contextlib import closing
from pathlib import Path
import shutil
import sqlite3
from tempfile import TemporaryDirectory
import os
import time
import unittest
from commonUtils.filesystem.index import DirectoryCache
from commonUtils.runtime.operations import OperationCancelled


def _tree(root, tag, *, folders=5, files=20):
    for index in range(folders):
        folder = root / f'd{index}'
        folder.mkdir(parents=True, exist_ok=True)
        for number in range(files):
            (folder / f'{tag}{number}.txt').write_text(tag)


def _replace_files(root, tag):
    """Delete half of every folder's files and add as many new ones."""
    for folder in sorted(root.iterdir()):
        for path in sorted(folder.iterdir())[:10]:
            path.unlink()
        for number in range(10):
            (folder / f'{tag}{number}.txt').write_text(tag)
    future = time.time() + 5  # mtime granularity must not hide the change
    for folder in root.iterdir():
        os.utime(folder, (future, future))


class IndexPruneTests(unittest.TestCase):
    def setUp(self):
        self.temporary = TemporaryDirectory(); self.addCleanup(self.temporary.cleanup)
        self.base = Path(self.temporary.name)
        self.root = self.base / 'files'
        _tree(self.root, 'a')
        self.cache = DirectoryCache(database=self.base / 'cache' / 'index.sqlite3')
        self.addCleanup(self.cache.close)

    def _count(self, sql, *parameters):
        with closing(sqlite3.connect(self.cache.database)) as db:
            return db.execute(sql, parameters).fetchone()[0]

    def _unlinked(self):
        return (self._count('SELECT count(*) FROM entry_records r WHERE NOT EXISTS '
                            '(SELECT 1 FROM generation_entries g WHERE g.record_id=r.id)'),
                self._count('SELECT count(*) FROM entry_nodes n WHERE NOT EXISTS '
                            '(SELECT 1 FROM entry_records r WHERE r.node_id=n.id)'))

    def _cancel_partway(self, **options):
        calls = [0]
        def cancelled():
            calls[0] += 1
            return calls[0] > 40
        with self.assertRaises(OperationCancelled):
            self.cache.get(self.root, cancelled=cancelled, **options)

    def test_resumed_scan_drops_records_of_files_deleted_meanwhile(self):
        self.cache.get(self.root)
        _replace_files(self.root, 'b')
        self._cancel_partway(refresh=True)
        self.assertIsNotNone(self._count('SELECT building FROM roots'))
        _replace_files(self.root, 'c')
        snapshot = self.cache.get(self.root)
        on_disk = sum(1 for _ in self.root.rglob('*'))
        self.assertEqual(len(snapshot.entries), on_disk)
        self.assertEqual(self._unlinked(), (0, 0))
        self.assertEqual(self._count('SELECT count(*) FROM entry_records'), on_disk)

    def test_prune_forgets_vanished_roots_and_keeps_existing_ones(self):
        gone = self.base / 'gone'
        _tree(gone, 'g', folders=2, files=3)
        self.cache.get(self.root)
        self.cache.get(gone)
        volume = self.base / 'volume'
        _tree(volume / 'project', 'v', folders=1, files=2)
        self.cache.get(volume / 'project')
        shutil.rmtree(gone)
        shutil.rmtree(volume)  # As if unmounted: the parent is missing too.
        result = self.cache.prune()
        self.assertEqual(result['roots'], 1)
        self.assertEqual(self.cache.roots(), sorted([str(self.root), str(volume / 'project')]))
        self.assertEqual(self._unlinked(), (0, 0))
        self.assertEqual(len(self.cache.get(self.root).entries), 105)

    def test_prune_keeps_a_recent_paused_scan_and_retires_an_abandoned_one(self):
        self._cancel_partway()
        building = self._count('SELECT building FROM roots')
        self.assertIsNotNone(building)
        self.assertEqual(self.cache.prune()['scans'], 0)
        self.assertEqual(self._count('SELECT building FROM roots'), building)
        result = self.cache.prune(stale_after=-1)
        self.assertEqual(result['scans'], 1)
        self.assertEqual(self._count('SELECT count(*) FROM scans'), 0)
        self.assertEqual(self.cache.roots(), [])
        self.assertEqual(self._count('SELECT count(*) FROM entry_records'), 0)
        self.assertEqual(len(self.cache.get(self.root).entries), 105)

    def test_prune_removes_metadata_left_unlinked_by_earlier_versions(self):
        self.cache.get(self.root)
        with closing(sqlite3.connect(self.cache.database)) as db:
            db.execute("INSERT INTO entry_nodes(parent_id,name,name_fold,sort_key) "
                       "SELECT parent_id,'stale','stale',sort_key FROM entry_nodes LIMIT 1")
            db.execute("INSERT INTO entry_records(node_id,directory,size,modified,symlink,identity) "
                       "SELECT max(id),0,1,1,0,'{}' FROM entry_nodes")
            db.execute('INSERT INTO scans(root,recursive) VALUES(?,1)', (str(self.base / 'unowned'),))
            db.commit()
        result = self.cache.prune()
        self.assertEqual((result['records'], result['nodes'], result['scans']), (1, 1, 1))
        self.assertEqual(self._unlinked(), (0, 0))
        self.assertEqual(len(self.cache.get(self.root).entries), 105)

    def test_idle_runner_prunes_once_per_interval_and_yields_to_jobs(self):
        from commonUtils.filesystem.index.coordinator import IndexCoordinator
        gone = self.base / 'gone'
        _tree(gone, 'g', folders=1, files=2)
        self.cache.get(gone)
        shutil.rmtree(gone)
        coordinator = IndexCoordinator(self.cache)
        coordinator.submit(self.root)  # A queued job interrupts maintenance.
        self.assertIsNone(coordinator._prune_when_idle(self.cache, lambda: False))
        self.assertFalse(coordinator.prune_marker.exists())
        with closing(sqlite3.connect(coordinator.path)) as db:
            db.execute("UPDATE jobs SET state='done'"); db.commit()
        self.assertEqual(coordinator._prune_when_idle(self.cache, lambda: False)['roots'], 1)
        self.assertTrue(coordinator.prune_marker.exists())
        self.assertIsNone(coordinator._prune_when_idle(self.cache, lambda: False))  # Not due yet.

    def test_cancelled_prune_keeps_committed_batches_and_finishes_later(self):
        self.cache.get(self.root)
        shutil.rmtree(self.root / 'd0')
        _replace_files(self.root, 'b')
        with self.assertRaises(OperationCancelled):
            self.cache.prune(cancelled=lambda: True)
        self.cache.prune()
        self.assertEqual(self._unlinked(), (0, 0))


if __name__ == '__main__':
    unittest.main()
