"""Resource moves and copies preserve conflict policy, streaming and verification."""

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
import unittest
import errno
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from commonUtils.runtime.resources.local import LocalFiles
from commonUtils.runtime.resources.mutations import (copy_resource, delete_resource, inventory, move_resource,
                                                    resource_digest)


class ResourceOperationsTests(unittest.TestCase):
    def test_local_replace_retries_windows_sharing_errors_and_rechecks_revision(self):
        from functools import partial
        import os
        from commonUtils.runtime.resources import local

        for external_change in (False, True):
            with self.subTest(external_change=external_change), TemporaryDirectory() as directory:
                root = Path(directory)
                target, staged = root / 'note.md', root / '.staged.md'
                target.write_bytes(b'original')
                staged.write_bytes(b'updated')
                provider = LocalFiles(root)
                revision = provider.entry(target)['revision']
                original_replace = os.replace
                sharing = PermissionError('Access denied')
                sharing.winerror = 5

                def briefly_blocked(source, destination):
                    if replace.call_count == 1:
                        if external_change:
                            target.write_bytes(b'external edit')
                        raise sharing
                    original_replace(source, destination)

                retry = partial(local.retry_sharing_violations, windows=True)
                with patch.object(local, 'retry_sharing_violations', retry), \
                     patch.object(local.os, 'replace', side_effect=briefly_blocked) as replace:
                    if external_change:
                        with self.assertRaisesRegex(ValueError, 'File changed'):
                            provider.replace_created(staged, target, revision)
                    else:
                        provider.replace_created(staged, target, revision)

                self.assertEqual(replace.call_count, 1 if external_change else 2)
                self.assertEqual(target.read_bytes(), b'external edit' if external_change else b'updated')
                self.assertEqual(staged.exists(), external_change)

    def test_streamed_move_reports_copy_and_verification_bytes_and_preserves_native_transfer_hook(self):
        from contextlib import contextmanager
        import io
        class Source(LocalFiles):
            def entry(self, path):
                row = super().entry(path)
                if not row['directory']:
                    row['size'] += 48  # Synthetic ciphertext header overhead.
                return row
            @contextmanager
            def open(self, path):
                data = (self.root / path).read_bytes()
                stream = io.BytesIO(data)
                stream.size = len(data)
                stream.transfer_source = lambda: 'native-source'
                yield stream
            def local_move_path(self, path):
                return None
        class Target(LocalFiles):
            def create_file(self, path, stream, **kwargs):
                self.native_hook = stream.crypt_transfer and stream.transfer_source()
                super().create_file(path, stream, **kwargs)
        with TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'source').mkdir()
            (root / 'target').mkdir()
            source, target = Source(root / 'source'), Target(root / 'target')
            (source.root / 'video').write_bytes(b'x' * (1024 * 1024 + 1))
            values = []
            move_resource(source, 'video', target, 'video', progress=lambda **value: values.append(value))
            copied = [value for value in values if value['phase'] == 'Copying']
            verified = [value for value in values if value['phase'] == 'Verifying']
            self.assertEqual(copied[-1]['done'], 1024 * 1024 + 1)
            self.assertEqual(verified[-1]['done'], 2 * (1024 * 1024 + 1))
            self.assertEqual(verified[-1]['done'], verified[-1]['total'])
            self.assertEqual(target.native_hook, 'native-source')
            self.assertEqual(values[-1]['phase'], 'Publishing destination')

    def test_cross_root_local_move_preserves_inode_and_never_opens_streams(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'received').mkdir()
            (root / 'movies').mkdir()
            source, target = LocalFiles(root / 'received'), LocalFiles(root)
            original = source.root / 'video.mkv'
            original.write_bytes(b'video')
            inode = original.stat().st_ino
            with patch.object(source, 'open', side_effect=AssertionError('No streaming')), \
                    patch.object(target, 'create_file', side_effect=AssertionError('No copying')):
                move_resource(source, 'video.mkv', target, 'movies/video.mkv')
            self.assertFalse(original.exists())
            self.assertEqual((root / 'movies/video.mkv').stat().st_ino, inode)

    def test_cross_root_local_move_preserves_conflicts_and_honors_custom_rename_policy(self):
        class Guarded(LocalFiles):
            def rename(self, source, destination):
                raise PermissionError('Custom policy')
        with TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'received').mkdir()
            source, target = LocalFiles(root / 'received'), LocalFiles(root)
            (source.root / 'video').write_bytes(b'source')
            (root / 'video').write_bytes(b'existing')
            with self.assertRaises(FileExistsError):
                move_resource(source, 'video', target, 'video')
            self.assertEqual((root / 'video').read_bytes(), b'existing')
            self.assertEqual((source.root / 'video').read_bytes(), b'source')
            self.assertIsNone(Guarded(source.root).local_move_path('video'))

    def test_windows_listing_queries_actual_link_count_instead_of_direntry_cache(self):
        import os
        from types import SimpleNamespace
        from commonUtils.runtime.resources import local
        with TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'note.md').write_text('note')
            # Windows DirEntry.stat() omits the link count. Path.stat() must
            # still distinguish an ordinary file from an actual hard link.
            with patch.object(local, 'os', SimpleNamespace(name='nt', scandir=os.scandir)):
                self.assertEqual(LocalFiles(root).list_names()[0]['size'], 4)
                os.link(root / 'note.md', root / 'second.md')
                with self.assertRaisesRegex(ValueError, 'independent regular'):
                    LocalFiles(root).list_names()

    def test_name_listing_handles_disappearance_and_rejects_folder_replacement(self):
        from contextlib import contextmanager
        import os
        with TemporaryDirectory() as directory:
            root = Path(directory)
            folder = root / 'Folder'
            folder.mkdir()
            (folder / 'note.md').write_text('note')
            provider = LocalFiles(root)
            scan = os.scandir
            @contextmanager
            def disappearing(path):
                with scan(path) as entries:
                    children = list(entries)
                (folder / 'note.md').unlink()
                yield children
            with patch('commonUtils.runtime.resources.local.os.scandir', side_effect=disappearing):
                self.assertEqual(provider.list_names('Folder'), [])
            @contextmanager
            def replaced(path):
                with scan(path) as entries:
                    yield entries
                folder.rename(root / 'Previous')
                folder.mkdir()
            with patch('commonUtils.runtime.resources.local.os.scandir', side_effect=replaced):
                with self.assertRaisesRegex(ValueError, 'changed during listing'):
                    provider.list_names('Folder')

    def test_name_listing_skips_metadata_and_preserves_adapter_policy(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'Folder').mkdir()
            (root / 'note.md').write_text('note')
            provider = LocalFiles(root)
            with patch.object(provider, 'entry', side_effect=AssertionError('No rich metadata')):
                rows = provider.list_names()
            self.assertEqual({row['path']: row['directory'] for row in rows},
                             {'Folder': True, 'note.md': False})
            class Filtered(LocalFiles):
                def list(self, path='', *, cancelled=lambda: False):
                    return [row for row in super().list(path, cancelled=cancelled) if row['directory']]
            self.assertEqual([row['path'] for row in Filtered(root).list_names()], ['Folder'])
            class CustomEntry(LocalFiles):
                def entry(self, path):
                    return dict(super().entry(path), size=123)
            self.assertTrue(all(row['size'] == 123 for row in CustomEntry(root).list_names()))
            self.assertEqual(next(row['size'] for row in rows if row['name'] == 'note.md'), 4)
            from commonUtils.runtime.operations import OperationCancelled
            with self.assertRaises(OperationCancelled):
                provider.list_names(cancelled=lambda: True)
            (root / 'linked').symlink_to(root / 'note.md')
            with self.assertRaises(ValueError):
                provider.list_names()
            (root / 'linked').unlink()
            import os
            os.link(root / 'note.md', root / 'hardlink')
            with self.assertRaises(ValueError):
                provider.list_names()

    def test_name_listing_respects_protected_descendants(self):
        from commonUtils.filesystem.local_access import protect_local_root
        with TemporaryDirectory() as directory:
            root = Path(directory)
            protected = root / 'private'
            protected.mkdir()
            release = protect_local_root(self.id(), protected, 'Use the provider')
            try:
                provider = LocalFiles(root)
                for listing in (provider.list, provider.list_names):
                    with self.subTest(listing=listing.__name__), self.assertRaises(PermissionError):
                        listing()
            finally:
                release()

    def test_rich_listing_reuses_metadata_with_the_same_rows_as_entry(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'Folder').mkdir()
            (root / 'note.md').write_text('note')
            (root / '.hidden.md').write_text('hidden')
            provider = LocalFiles(root)
            names = ('Folder', '.hidden.md', 'note.md')
            self.assertEqual(provider.list(), [provider.entry(name) for name in names])

    def test_file_presence_uses_the_same_guards_as_opening(self):
        from commonUtils.filesystem.local_access import protect_local_root
        with TemporaryDirectory() as directory:
            root = Path(directory)
            private = root / 'Private'
            private.mkdir()
            (private / 'secret.md').touch()
            (root / 'note.md').touch()
            (root / 'alias.md').symlink_to(root / 'note.md')
            release = protect_local_root(self, private, 'Use the provider')
            self.addCleanup(release)
            paths = ('note.md', 'missing.md', 'Private', 'Private/secret.md', 'alias.md')
            self.assertEqual(LocalFiles(root).existing_files(paths), {'note.md'})

    def test_nonblocking_source_does_not_create_a_truncated_local_resource(self):
        from io import BytesIO
        class WouldBlock(BytesIO):
            def read(self, limit=-1):
                if self.tell():
                    return None
                return super().read(1)
        with TemporaryDirectory() as directory:
            provider = LocalFiles(directory)
            with self.assertRaises(BlockingIOError):
                provider.create_file('copy', WouldBlock(b'complete'))
            self.assertEqual(list(provider.root.iterdir()), [])

    def test_verification_cannot_treat_would_block_as_empty_content(self):
        from contextlib import contextmanager
        from commonUtils.runtime.resources.mutations import save_resource_bytes
        class WouldBlock:
            def read(self, limit):
                return None
        with TemporaryDirectory() as directory:
            provider = LocalFiles(directory)
            @contextmanager
            def unavailable(path):
                # Storage corruption plus a nonblocking verifier must not look
                # like a verified empty save or publish the corrupted stage.
                (provider.root / path).write_bytes(b'corrupted')
                yield WouldBlock()
            with patch.object(provider, 'open', side_effect=unavailable):
                with self.assertRaises(BlockingIOError):
                    save_resource_bytes(provider, 'copy', b'')
            self.assertEqual(list(provider.root.iterdir()), [])

    def test_recursive_move_collisions_and_self_moves(self):
        with TemporaryDirectory() as directory:
            a, b = Path(directory) / 'a', Path(directory) / 'b'
            a.mkdir(); b.mkdir()
            source, destination = LocalFiles(a), LocalFiles(b)
            source.mkdir('folder'); source.mkdir('folder/empty')
            (a / 'folder/note').write_bytes(b'private bytes')
            with self.assertRaises(ValueError):
                move_resource(source, 'folder', source, 'folder/child')
            move_resource(source, 'folder', destination, 'moved')
            self.assertFalse((a / 'folder').exists())
            self.assertEqual((b / 'moved/note').read_bytes(), b'private bytes')
            self.assertTrue((b / 'moved/empty').is_dir())
            destination.mkdir('occupied')
            with self.assertRaises(FileExistsError):
                destination.rename('moved', 'occupied')
            delete_resource(destination, 'moved')
            self.assertEqual([r['name'] for r in destination.list()], ['occupied'])

    def test_verification_failure_conflict_and_cancellation_preserve_source(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'a').mkdir(); (root / 'b').mkdir()
            a, b = LocalFiles(root / 'a'), LocalFiles(root / 'b')
            (a.root / 'note').write_bytes(b'original')
            original_create = b.create_file
            def corrupt(path, stream, **kwargs):
                original_create(path, stream, **kwargs)
                (b.root / path).write_bytes(b'bad')
            with patch.object(b, 'create_file', side_effect=corrupt), patch(
                    'commonUtils.runtime.resources.mutations.rename_exclusive',
                    side_effect=OSError(errno.EXDEV, 'Different filesystem')):
                with self.assertRaisesRegex(ValueError, 'verification'):
                    move_resource(a, 'note', b, 'copy')
            self.assertFalse(list(b.root.iterdir()))
            self.assertEqual((a.root / 'note').read_bytes(), b'original')
            (b.root / 'copy').write_bytes(b'existing')
            with self.assertRaises(FileExistsError):
                move_resource(a, 'note', b, 'copy')
            self.assertEqual((b.root / 'copy').read_bytes(), b'existing')
            with self.assertRaises(Exception):
                move_resource(a, 'note', b, 'new', cancelled=lambda: True)
            self.assertTrue((a.root / 'note').exists())
            before = inventory(a, 'note')
            (a.root / 'note').write_bytes(b'changed')
            with self.assertRaises(ValueError):
                delete_resource(a, 'note', expected=before)

    def test_copy_replaces_only_reviewed_file_revision(self):
        with TemporaryDirectory() as directory:
            files = LocalFiles(Path(directory))
            (files.root / 'a').write_text('first')
            (files.root / 'b').write_text('second')
            revision = files.entry('b')['revision']
            (files.root / 'b').write_text('changed after selection')
            with self.assertRaises(ValueError):
                copy_resource(files, 'a', files, 'b', replace_revision=revision)
            self.assertEqual((files.root / 'b').read_text(), 'changed after selection')
            copy_resource(files, 'a', files, 'b', replace_revision=files.entry('b')['revision'])
            self.assertEqual((files.root / 'b').read_text(), 'first')
            with self.assertRaises(ValueError):
                copy_resource(files, 'a', files, 'a', replace_revision=files.entry('a')['revision'])
            self.assertEqual(sorted(p.name for p in files.root.iterdir()), ['a', 'b'])

    def test_copy_publishes_verified_tree_and_keeps_source(self):
        from hashlib import sha256
        with TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'a' / 'folder' / 'inner').mkdir(parents=True); (root / 'b').mkdir()
            a, b = LocalFiles(root / 'a'), LocalFiles(root / 'b')
            (a.root / 'folder' / 'one.txt').write_bytes(b'one')
            (a.root / 'folder' / 'inner' / 'two.txt').write_bytes(b'two' * 1000)
            values = []
            result = copy_resource(a, 'folder', b, 'copy', progress=lambda **value: values.append(value),
                                   staging_prefix='.stage-')
            self.assertTrue(result.destination_published)
            self.assertEqual(result.source_state, 'unchanged')
            self.assertEqual((b.root / 'copy' / 'inner' / 'two.txt').read_bytes(), b'two' * 1000)
            self.assertEqual((a.root / 'folder' / 'one.txt').read_bytes(), b'one')
            self.assertEqual(sorted(path.name for path in b.root.iterdir()), ['copy'])
            self.assertEqual({value['phase'] for value in values}, {'Copying', 'Verifying'})
            self.assertEqual(resource_digest(b, 'copy/one.txt'), sha256(b'one').digest())
            with self.assertRaises(FileExistsError):
                copy_resource(a, 'folder', b, 'copy', staging_prefix='.stage-')
            self.assertEqual(sorted(path.name for path in b.root.iterdir()), ['copy'])

    def test_copy_verification_failure_and_source_change_leave_no_stage(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'a').mkdir(); (root / 'b').mkdir()
            a, b = LocalFiles(root / 'a'), LocalFiles(root / 'b')
            (a.root / 'note').write_bytes(b'original')
            original_create = b.create_file
            def corrupt(path, stream, **kwargs):
                original_create(path, stream, **kwargs)
                (b.root / path).write_bytes(b'bad')
            with patch.object(b, 'create_file', side_effect=corrupt):
                with self.assertRaisesRegex(ValueError, 'verification'):
                    copy_resource(a, 'note', b, 'copy')
            self.assertFalse(list(b.root.iterdir()))
            stale = inventory(a, 'note')
            (a.root / 'note').write_bytes(b'changed')
            with self.assertRaisesRegex(ValueError, 'Source changed'):
                copy_resource(a, 'note', b, 'copy', rows=stale)
            self.assertFalse(list(b.root.iterdir()))
            with self.assertRaises(Exception):
                copy_resource(a, 'note', b, 'copy', cancelled=lambda: True)
            self.assertFalse(list(b.root.iterdir()))

    def test_roots_links_and_traversal_rejected(self):
        with TemporaryDirectory() as directory:
            root = Path(directory); source = LocalFiles(root)
            for path in ('../outside', '/outside', 'a//b', 'a/./b', 'C:escape'):
                with self.assertRaises(ValueError): source.mkdir(path)
            with self.assertRaises(ValueError): delete_resource(source, '')
            (root / 'linked').symlink_to(root, target_is_directory=True)
            with self.assertRaises(ValueError): inventory(source, 'linked')

    def test_save_as_is_verified_no_clobber_and_view_aliases_rejected(self):
        from commonUtils.runtime.resources.mutations import save_resource_bytes
        with TemporaryDirectory() as directory:
            provider = LocalFiles(directory)
            save_resource_bytes(provider, 'first.txt', b'first')
            with self.assertRaises(FileExistsError):
                save_resource_bytes(provider, 'first.txt', b'overwrite')
            self.assertEqual((provider.root / 'first.txt').read_bytes(), b'first')
            before = provider.entry('first.txt')['revision']
            save_resource_bytes(provider, 'first.txt', b'changed', expected_revision=before)
            with self.assertRaises(ValueError):
                save_resource_bytes(provider, 'first.txt', b'stale', expected_revision=before)
            alias = LocalFiles(directory)
            alias.storage_namespace = 'other-view'
            with self.assertRaisesRegex(ValueError, 'provider views'):
                move_resource(provider, 'first.txt', alias, 'other.txt')
            self.assertEqual([p.name for p in provider.root.iterdir()], ['first.txt'])

    def test_save_transaction_failure_and_cancellation_never_publish(self):
        from commonUtils.persistence.publication import save_transaction
        for failure in ('stage', 'verify', 'revalidate', 'cancel', None):
            events = []
            def validate():
                events.append('validate')
                if failure == 'revalidate' and events.count('validate') == 2:
                    raise ValueError('stale')
            def stage():
                events.append('stage')
                if failure == 'stage': raise ValueError('write failed')
            def verify():
                events.append('verify')
                if failure == 'verify': raise ValueError('corrupt')
                return 'document'
            def run():
                return save_transaction(stage=stage, verify=verify, validate=validate,
                    publish=lambda: events.append('publish'), cleanup=lambda: events.append('cleanup'),
                    cancelled=lambda: failure == 'cancel' and 'verify' in events)
            if failure:
                with self.assertRaises(Exception): run()
                self.assertNotIn('publish', events)
            else:
                self.assertEqual(run(), 'document')
                self.assertIn('publish', events)
            self.assertEqual(events[-1], 'cleanup')

    def test_read_only_capabilities_prevent_mutations(self):
        from commonUtils.runtime.resources.provider import ResourceCapabilities
        from commonUtils.runtime.resources.mutations import save_resource_bytes
        with TemporaryDirectory() as directory:
            provider = LocalFiles(directory)
            (provider.root / 'note').write_bytes(b'original')
            provider.capabilities = ResourceCapabilities()
            for operation in (lambda: save_resource_bytes(provider, 'copy', b'new'),
                              lambda: delete_resource(provider, 'note'),
                              lambda: move_resource(provider, 'note', provider, 'renamed')):
                with self.assertRaises(PermissionError): operation()
            self.assertEqual((provider.root / 'note').read_bytes(), b'original')
            self.assertEqual(len(list(provider.root.iterdir())), 1)

    def test_move_reports_published_destination_and_partial_source_cleanup(self):
        from commonUtils.runtime.operations import MutationIncomplete
        with TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'a').mkdir(); (root / 'b').mkdir()
            source, target = LocalFiles(root / 'a'), LocalFiles(root / 'b')
            source.mkdir('folder')
            (source.root / 'folder/one').write_bytes(b'one')
            (source.root / 'folder/two').write_bytes(b'two')
            remove = source.remove_empty
            calls = []
            def interrupted(path, revision):
                if calls: raise OSError('injected cleanup failure')
                remove(path, revision)
                calls.append(path)
            with patch.object(source, 'remove_empty', side_effect=interrupted), patch(
                    'commonUtils.runtime.resources.mutations.rename_exclusive',
                    side_effect=OSError(errno.EXDEV, 'Different filesystem')):
                with self.assertRaises(MutationIncomplete) as caught:
                    move_resource(source, 'folder', target, 'saved')
            result = caught.exception.result
            self.assertTrue(result.destination_published)
            self.assertEqual(result.source_state, 'partial')
            self.assertEqual(result.removed_paths, tuple(calls))
            self.assertEqual((target.root / 'saved/one').read_bytes(), b'one')
            self.assertEqual((target.root / 'saved/two').read_bytes(), b'two')

    def test_saved_destination_is_reported_when_cleanup_fails(self):
        from commonUtils.persistence.publication import save_transaction
        from commonUtils.runtime.operations import MutationIncomplete
        events = []
        def cleanup(): raise OSError('cleanup')
        with self.assertRaises(MutationIncomplete) as caught:
            save_transaction(stage=lambda: None, verify=lambda: None, validate=lambda: None,
                             publish=lambda: events.append('published'), cleanup=cleanup)
        self.assertTrue(caught.exception.result.destination_published)
        self.assertEqual(events, ['published'])

    def test_no_late_cancellation_after_successful_publication(self):
        from commonUtils.persistence.publication import save_transaction
        published = []
        result = save_transaction(stage=lambda: None, verify=lambda: 'saved', validate=lambda: None,
            publish=lambda: published.append(True), cleanup=lambda: None, cancelled=lambda: bool(published))
        self.assertEqual(result, 'saved')

    def test_move_reports_retained_source_after_publication(self):
        from commonUtils.runtime.operations import MutationIncomplete
        with TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'a').mkdir(); (root / 'b').mkdir()
            source, target = LocalFiles(root / 'a'), LocalFiles(root / 'b')
            (source.root / 'note').write_bytes(b'original')
            with patch.object(source, 'remove_empty', side_effect=PermissionError('denied')), patch(
                    'commonUtils.runtime.resources.mutations.rename_exclusive',
                    side_effect=OSError(errno.EXDEV, 'Different filesystem')):
                with self.assertRaises(MutationIncomplete) as caught:
                    move_resource(source, 'note', target, 'saved')
            self.assertTrue(caught.exception.result.destination_published)
            self.assertEqual(caught.exception.result.source_state, 'unchanged')
            self.assertEqual((source.root / 'note').read_bytes(), (target.root / 'saved').read_bytes())

    def test_folder_and_rename_entrypoints_check_capability_and_cancellation(self):
        from commonUtils.runtime.resources.mutations import create_resource_folder, rename_resource
        from commonUtils.runtime.resources.provider import ResourceCapabilities
        from commonUtils.runtime.operations import OperationCancelled
        with TemporaryDirectory() as directory:
            provider = LocalFiles(directory)
            provider.capabilities = ResourceCapabilities()
            with self.assertRaises(PermissionError): create_resource_folder(provider, 'folder')
            provider.capabilities = LocalFiles.capabilities
            with self.assertRaises(OperationCancelled): create_resource_folder(provider, 'folder', cancelled=lambda: True)
            create_resource_folder(provider, 'folder')
            with self.assertRaises(OperationCancelled): rename_resource(provider, 'folder', 'renamed', cancelled=lambda: True)
            self.assertTrue((provider.root / 'folder').is_dir())
