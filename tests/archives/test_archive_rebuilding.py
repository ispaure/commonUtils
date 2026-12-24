"""Member replacement preserves unrelated content, attributes, order and comments."""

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
from io import BytesIO
from contextlib import contextmanager
from unittest.mock import patch
import unittest
from zipfile import ZipFile, ZIP_STORED
from commonUtils.archives.rebuilding import content_manifest, patched_manifest, rewrite_members
from commonUtils.runtime.operations import OperationCancelled


class ArchiveRebuildingTests(unittest.TestCase):
    def source(self):
        data = BytesIO()
        with ZipFile(data, 'w') as archive:
            archive.comment = b'kept'
            archive.writestr('untouched', b'payload')
            archive.writestr('metadata', b'before')
            archive.writestr('first', b'kind')
            archive.writestr('empty/', b'')
        data.seek(0)
        return data

    def test_replacements_additions_and_container_options(self):
        target = BytesIO()
        with ZipFile(self.source()) as original, ZipFile(target, 'w') as output:
            replacements = {'metadata': b'after', 'added': b'new'}
            expected = patched_manifest(original, replacements)
            self.assertEqual(rewrite_members(original, output, replacements, first=('first',), stored=('first',)), expected)
        target.seek(0)
        with ZipFile(target) as result:
            self.assertEqual(result.comment, b'kept')
            self.assertEqual(result.namelist()[0], 'first')
            self.assertEqual(result.getinfo('first').compress_type, ZIP_STORED)
            self.assertEqual(result.read('untouched'), b'payload')
            self.assertEqual(content_manifest(result), expected)

    def test_duplicate_member_names_are_refused_without_naming_them(self):
        import warnings
        data = BytesIO()
        with warnings.catch_warnings():
            warnings.simplefilter('ignore')
            with ZipFile(data, 'w') as archive:
                archive.writestr('Sample Page.jpg', b'one')
                archive.writestr('Sample Page.jpg', b'two')
        data.seek(0)
        with ZipFile(data) as original, ZipFile(BytesIO(), 'w') as output, \
                warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter('always')
            with self.assertRaises(ValueError) as raised:
                rewrite_members(original, output, {'metadata': b'x'})
        self.assertNotIn('Sample', str(raised.exception))
        self.assertEqual(caught, [])

    def test_one_pass_include_selection_retains_every_selected_member(self):
        for factory in (tuple, list, iter):
            with self.subTest(factory=factory.__name__):
                target = BytesIO()
                with ZipFile(self.source()) as original, ZipFile(target, 'w') as output:
                    rewrite_members(original, output, {}, include=factory(('metadata', 'first')))
                target.seek(0)
                with ZipFile(target) as result:
                    self.assertEqual(result.namelist(), ['metadata', 'first'])
                    self.assertEqual(result.read('metadata'), b'before')
                    self.assertEqual(result.read('first'), b'kind')

    def test_one_pass_stored_selection_applies_after_unselected_members(self):
        from zipfile import ZIP_DEFLATED
        for factory in (tuple, list, iter):
            with self.subTest(factory=factory.__name__):
                source, target = BytesIO(), BytesIO()
                with ZipFile(source, 'w', compression=ZIP_DEFLATED) as archive:
                    archive.writestr('untouched', b'compressed')
                    archive.writestr('stored', b'plain')
                source.seek(0)
                with ZipFile(source) as original, ZipFile(target, 'w', compression=ZIP_DEFLATED) as output:
                    rewrite_members(original, output, {}, stored=factory(('stored',)))
                target.seek(0)
                with ZipFile(target) as result:
                    self.assertEqual(result.getinfo('untouched').compress_type, ZIP_DEFLATED)
                    self.assertEqual(result.getinfo('stored').compress_type, ZIP_STORED)
                    self.assertEqual(result.read('stored'), b'plain')

    def test_retained_member_short_writes_preserve_full_content(self):
        target = BytesIO()
        with ZipFile(self.source()) as original, ZipFile(target, 'w') as output:
            native_open = output.open
            @contextmanager
            def partial_open(*args, **kwargs):
                with native_open(*args, **kwargs) as stream:
                    class PartialWriter:
                        def write(self, data):
                            return stream.write(data[:3])
                    yield PartialWriter()
            with patch.object(output, 'open', side_effect=partial_open):
                expected = rewrite_members(original, output, {})
        target.seek(0)
        with ZipFile(target) as result:
            self.assertEqual(content_manifest(result), expected)
            self.assertEqual(result.read('untouched'), b'payload')

    def test_retained_member_nonprogress_write_does_not_report_a_manifest(self):
        for count, error in ((None, BlockingIOError), (0, OSError)):
            with self.subTest(count=count):
                with ZipFile(self.source()) as original, ZipFile(BytesIO(), 'w') as output:
                    native_open = output.open
                    @contextmanager
                    def blocked_open(*args, **kwargs):
                        with native_open(*args, **kwargs):
                            class BlockedWriter:
                                def write(self, data):
                                    return count
                            yield BlockedWriter()
                    with patch.object(output, 'open', side_effect=blocked_open):
                        with self.assertRaises(error):
                            rewrite_members(original, output, {})

    def test_cancellation_and_member_bounds(self):
        with ZipFile(self.source()) as original, ZipFile(BytesIO(), 'w') as output:
            with self.assertRaises(OperationCancelled): rewrite_members(original, output, {}, cancelled=lambda: True)
            with self.assertRaises(ValueError): rewrite_members(original, output, {}, max_member_bytes=1)

    def test_filtered_rewrite_uses_the_same_plan_and_preserves_member_metadata(self):
        from zipfile import ZipInfo
        from commonUtils.archives.rebuilding import member_plan
        source, target = BytesIO(), BytesIO()
        with ZipFile(source, 'w') as original:
            info = ZipInfo('é😀.txt', (2020, 1, 2, 3, 4, 6))
            info.comment, info.external_attr = b'entry comment', 0o100755 << 16
            original.writestr(info, b'before')
            original.writestr('removed', b'not copied')
        source.seek(0)
        with ZipFile(source) as original, ZipFile(target, 'w') as output:
            output.comment = b'caller-owned'
            plan = tuple(member_plan(original, {'é😀.txt': b'after', 'added': b'new'}, include={'é😀.txt'}))
            self.assertEqual([item.name for item in plan], ['é😀.txt', 'added'])
            expected = rewrite_members(original, output, {'é😀.txt': b'after', 'added': b'new'},
                                       include={'é😀.txt'}, preserve_comment=False)
        target.seek(0)
        with ZipFile(target) as result:
            self.assertEqual(content_manifest(result), expected)
            self.assertEqual(result.comment, b'caller-owned')
            info = result.getinfo('é😀.txt')
            self.assertEqual(info.comment, b'entry comment')
            self.assertEqual(info.external_attr, 0o100755 << 16)
            self.assertEqual(info.date_time, (2020, 1, 2, 3, 4, 6))
