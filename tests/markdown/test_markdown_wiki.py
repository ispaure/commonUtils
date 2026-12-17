"""Directory landing pages, title rules, search ancestry and editor navigation."""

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
import os
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from pathlib import Path
from unittest.mock import patch

from commonUtils.tests.qt_test_case import QtTestCase
from commonUtils.ui import pyside as qt
from commonUtils.ui.markdown import MarkdownViewer, open_markdown
from commonUtils.filesystem.directories import Directory


class WikiViewerTests(QtTestCase):
    def setUp(self):
        self.app = qt.QApplication.instance() or qt.QApplication([])

    def test_page_feedback_covers_reads_history_and_failure(self):
        with self.temporary_directory() as temporary:
            root = Path(temporary).resolve()
            first, second = root / 'first.md', root / 'second.md'
            first.write_text('# First')
            second.write_text('# Second')
            viewer = MarkdownViewer(first, directory=root)
            viewer.resize(1100, 700)
            viewer.show()
            self.app.processEvents()
            self.assertFalse(viewer.wiki.up_button.isHidden())
            self.assertIs(viewer.wiki.up_button.parentWidget(), viewer.navigation)
            origin = lambda widget: widget.mapTo(viewer, qt.QPoint(0, 0))
            self.assertLess(origin(viewer.navigation).x() + viewer.navigation.width(), origin(viewer.toc_button).x())
            self.assertEqual(viewer.navigation_toolbar.indexOf(viewer.navigation), 0)
            original = viewer._render_page
            def render(*args):
                self.assertFalse(viewer.page_loading.isHidden())
                self.assertEqual(qt.QApplication.overrideCursor().shape(), qt.Qt.CursorShape.WaitCursor)
                return original(*args)
            with patch.object(viewer, '_render_page', side_effect=render):
                self.assertTrue(viewer.open_document(second))
                viewer.back()
                self.assertEqual(viewer.current_path, first)
                second.unlink()
                viewer.forward()
            self.assertTrue(viewer.page_loading.isHidden())
            self.assertIsNone(qt.QApplication.overrideCursor())
            self.assertIn('Cannot open', viewer.status.text())
            viewer.close()

    def test_library_search_shares_toolbar_row_above_the_tree(self):
        with self.temporary_directory() as temporary:
            root = Path(temporary).resolve()
            (root / 'first.md').write_text('# First')
            viewer = MarkdownViewer(root / 'first.md', directory=root)
            viewer.resize(1100, 700)
            viewer.show()
            self.app.processEvents()
            search, tree, navigation = viewer.wiki.search, viewer.wiki.tree, viewer.navigation
            origin = lambda widget: widget.mapTo(viewer, qt.QPoint(0, 0))
            self.assertEqual(origin(search).y(), origin(navigation).y())
            self.assertEqual((origin(search).x(), search.width()), (origin(tree).x(), tree.width()))
            # History controls start at the document's left edge, not the window's.
            self.assertEqual(origin(navigation).x(), origin(viewer.pages).x())
            history, tools = viewer.navigation_bar, viewer.toolbar.parentWidget()
            self.assertEqual(history.palette().color(history.backgroundRole()),
                             tools.palette().color(tools.backgroundRole()))
            self.assertEqual(origin(history).y(), origin(tools).y())
            self.assertFalse(viewer.toc_button.icon().isNull())
            self.assertEqual(viewer.toc_button.accessibleName(), 'Contents')
            controls = (viewer.toc_button, viewer.find_button, viewer.speech.anchor, viewer.appearance_button)
            positions = [viewer.toolbar.indexOf(control) for control in controls]
            self.assertEqual(positions, sorted(positions))
            self.assertEqual(positions[1], positions[0] + 1)
            self.assertFalse([label for label in viewer.wiki.findChildren(qt.QLabel)
                              if label.text() == 'Documentation Library'])
            viewer.wiki_splitter.setSizes([880, 210])
            self.app.processEvents()
            self.assertEqual(origin(history).y() + history.height(), origin(tools).y())
            viewer.wiki_splitter.setSizes([260, 830])
            self.app.processEvents()
            self.assertEqual(origin(history).y(), origin(tools).y())
            viewer.close()

    def test_source_fallback_applies_to_one_document_only(self):
        with self.temporary_directory() as temporary:
            root = Path(temporary).resolve()
            callout, plain = root / 'callout.md', root / 'plain.md'
            callout.write_text('# Callout\n\n> [!note] Title\n> > [!tip]\n> > nested\n')
            plain.write_text('# Plain\n\ntext\n')
            viewer = MarkdownViewer(plain, allow_edit=True, directory=root)
            self.assertIs(viewer.active_editor(), viewer.formatted_editor)
            self.assertTrue(viewer.open_document(callout))
            self.assertEqual(viewer.edit_mode.currentData(), 'source')
            self.assertIs(viewer.pages.currentWidget(), viewer.editor)
            formatted = viewer.edit_mode.model().item(viewer.edit_mode.findData('formatted'))
            self.assertFalse(formatted.isEnabled())
            self.assertIn('nested callouts', viewer.edit_mode.toolTip())
            marked = lambda: [entry.cursor.block().text() for entry in viewer.editor.extraSelections()
                              if entry.format.property(qt.QTextFormat.Property.FullWidthSelection)]
            self.assertEqual(marked(), ['> [!note] Title', '> > [!tip]', '> > nested'])
            self.assertTrue(viewer.open_document(plain))
            self.assertTrue(formatted.isEnabled())
            self.assertEqual(marked(), [])
            self.assertEqual(viewer.edit_mode.currentData(), 'formatted')
            self.assertIs(viewer.pages.currentWidget(), viewer.formatted_editor)
            viewer.set_edit_mode('source')
            self.assertTrue(viewer.open_document(callout))
            self.assertTrue(viewer.open_document(plain))
            self.assertEqual(viewer.edit_mode.currentData(), 'source')
            viewer.close()

    def test_callouts_round_trip_through_formatted_editing(self):
        with self.temporary_directory() as temporary:
            path = Path(temporary).resolve() / 'callout.md'
            path.write_text('# Callout\n\n> [!note] My *title*\n> first\n>\n> second\n\n'
                            '> [!TIP]-\n> folded\n\n> [!info]+ See [[Some Page|alias]] and [x](y.md)\n> linked\n\n'
                            '> plain quote\n\nafter\n')
            viewer = MarkdownViewer(path, allow_edit=True)
            self.assertIs(viewer.active_editor(), viewer.formatted_editor)
            cursor = viewer.formatted_editor.document().find('second')
            cursor.clearSelection()
            cursor.insertText(' edited')
            self.assertEqual(viewer.markdown_text(),
                             '# Callout\n\n> [!note] My *title*\n> first\n>\n> second edited\n\n'
                             '> [!TIP]-\n> folded\n\n> [!info]+ See [[Some Page|alias]] and [x](y.md)\n> linked\n\n'
                            '> plain quote\n\nafter\n')
            viewer.editor.document().setModified(False)
            viewer.close()

    def test_callout_bodies_that_qt_would_flatten_stay_in_source(self):
        from commonUtils.ui.markdown.callout_editing import blocking_lines
        for body, lines in (('> [!note] T\n> ## Sub\n> text\n', (0, 2)),
                            ('intro\n\n> [!note] T\n> Sub\n> ---\n', (2, 4)),
                            ('> [!note] T\n> ***\n', (0, 1)),
                            ('> [!note] T\n> text\nlazy\n', (0, 2)),
                            ('> [!note] See [[Page|alias]]\n> text\n', None)):
            with self.subTest(body=body):
                self.assertEqual(blocking_lines(body), lines)

    def test_repairing_source_re_enables_formatted(self):
        with self.temporary_directory() as temporary:
            path = Path(temporary).resolve() / 'broken.md'
            path.write_text('---\ntitle: x\n# Body\n')
            viewer = MarkdownViewer(path, allow_edit=True)
            formatted = viewer.edit_mode.model().item(viewer.edit_mode.findData('formatted'))
            self.assertEqual(viewer.edit_mode.currentData(), 'source')
            self.assertFalse(formatted.isEnabled())
            self.assertEqual([entry.cursor.block().text() for entry in viewer.editor.extraSelections()], ['---'])
            viewer.editor.setPlainText('---\ntitle: x\n---\n# Body\n')
            viewer._properties_timer.timeout.emit()
            self.assertTrue(formatted.isEnabled())
            self.assertEqual(viewer.editor.extraSelections(), [])
            viewer.set_edit_mode('formatted')
            self.assertIs(viewer.pages.currentWidget(), viewer.formatted_editor)
            viewer.editor.document().setModified(False)
            viewer.close()

    def test_repopulation_retires_referenced_items_without_a_pending_reset(self):
        with self.temporary_directory() as temporary:
            root = Path(temporary).resolve()
            first, second = root / 'first.md', root / 'second.md'
            first.write_text('# First')
            second.write_text('# Second')
            viewer = MarkdownViewer(first, directory=root)
            panel = viewer.wiki
            old = [panel.tree.topLevelItem(i) for i in range(panel.tree.topLevelItemCount())]
            panel.search.setText('Second')
            self.assertTrue(panel.timer.isActive())
            panel.populate()
            self.assertFalse(panel.timer.isActive())
            self.assertTrue(all(item.treeWidget() is None for item in old))
            self.assertEqual({item.text(0) for item in old}, {'First', 'Second'})
            self.assertEqual(panel.tree.topLevelItemCount(), 1)
            target = panel.tree.topLevelItem(0)
            panel.open_item(target)
            self.assertEqual(viewer.current_path, second)
            self.assertIs(panel.tree.currentItem(), target)
            viewer.close()

    def test_arrow_selection_opens_page_and_cancel_restores_selection(self):
        from PySide6.QtTest import QTest
        with self.temporary_directory() as temporary:
            root = Path(temporary).resolve() / 'docs'
            root.mkdir()
            home, child = root / 'docs.md', root / 'child.md'
            home.write_text('# Documentation')
            child.write_text('# Child')
            viewer = MarkdownViewer(home, directory=root, allow_edit=True)
            viewer.show()
            tree = viewer.wiki.tree
            self.assertEqual(tree.topLevelItemCount(), 1)
            self.assertTrue(tree.topLevelItem(0).isExpanded())
            tree.setFocus()
            QTest.keyClick(tree, qt.Qt.Key.Key_Down)
            self.assertEqual(viewer.current_path, child)
            self.assertEqual([Path(entry['url'].toLocalFile()) for entry in viewer.history], [home, child])
            viewer.set_edit_mode('source')
            viewer.editor.insertPlainText('Dirty')
            with patch.object(qt.QMessageBox, 'warning', return_value=qt.QMessageBox.StandardButton.Cancel) as warning:
                QTest.keyClick(tree, qt.Qt.Key.Key_Up)
            self.assertEqual(warning.call_count, 1)
            self.assertEqual(viewer.current_path, child)
            self.assertEqual(tree.currentItem().data(0, qt.Qt.ItemDataRole.UserRole), child)
            self.assertTrue(viewer.is_modified)
            with patch.object(qt.QMessageBox, 'warning', return_value=qt.QMessageBox.StandardButton.Cancel) as warning:
                QTest.mouseClick(tree.viewport(), qt.Qt.MouseButton.LeftButton,
                                 pos=tree.visualItemRect(tree.topLevelItem(0)).center())
            self.assertEqual(warning.call_count, 1)
            self.assertEqual(viewer.current_path, child)
            with patch.object(qt.QMessageBox, 'warning', return_value=qt.QMessageBox.StandardButton.Discard):
                viewer.back()
            self.assertEqual(viewer.current_path, home)
            viewer.close()

    def test_cross_wiki_links_and_history_switch_scope(self):
        with self.temporary_directory() as temporary:
            root = Path(temporary).resolve()
            scopes = [root / name / 'docs' for name in ('app', 'feature')]
            for scope in scopes:
                (scope / 'user').mkdir(parents=True)
                (scope / 'docs.md').write_text('# Documentation')
                (scope / 'user/user.md').write_text('# Usage')
            first, second = [scope / 'user/user.md' for scope in scopes]
            viewer = MarkdownViewer(first, directory=scopes[0])
            viewer.wiki.search.setText('Usage')
            viewer.follow_link(qt.QUrl.fromLocalFile(str(second)))
            self.assertEqual(viewer.wiki.catalog.root, scopes[1])
            self.assertEqual(viewer.wiki.search.text(), '')
            self.assertEqual(viewer.wiki.tree.currentItem().text(0), 'Usage')
            viewer.back()
            self.assertEqual(viewer.current_path, first)
            self.assertEqual(viewer.wiki.catalog.root, scopes[0])
            viewer.forward()
            self.assertEqual(viewer.wiki.catalog.root, scopes[1])
            viewer.close()

    def test_page_click_cancel_and_history_selection(self):
        with self.temporary_directory() as temporary:
            root = Path(temporary).resolve()
            first, second = root / 'README.md', root / 'second.md'
            first.write_text('# First\n\nHome')
            second.write_text('# Second\n\nOther')
            viewer = MarkdownViewer(directory=Directory(root), allow_edit=True)
            self.assertEqual(viewer.current_path, first)
            viewer.set_edit_mode('source')
            viewer.editor.insertPlainText('Dirty')
            target = next(viewer.wiki.tree.topLevelItem(i) for i in range(2)
                          if viewer.wiki.tree.topLevelItem(i).text(0) == 'Second')
            with patch.object(qt.QMessageBox, 'warning', return_value=qt.QMessageBox.StandardButton.Cancel):
                viewer.wiki.open_item(target)
            self.assertEqual(viewer.current_path, first)
            self.assertTrue(viewer.is_modified)
            self.assertEqual(viewer.wiki.tree.currentItem().text(0), 'First')
            with patch.object(qt.QMessageBox, 'warning', return_value=qt.QMessageBox.StandardButton.Discard):
                viewer.wiki.open_item(target)
            self.assertEqual(viewer.current_path, second)
            viewer.back()
            self.assertEqual(viewer.current_path, first)
            self.assertEqual(viewer.wiki.tree.currentItem().text(0), 'First')
            viewer.wiki.mode.setCurrentIndex(1)
            viewer.wiki.search.setText('Other')
            viewer.wiki.populate()
            self.assertEqual(viewer.wiki.tree.topLevelItemCount(), 1)
            self.assertEqual(viewer.wiki.tree.topLevelItem(0).text(0), 'Second')
            viewer.close()

    def test_window_directory_default_and_no_directory_layout(self):
        with self.temporary_directory() as temporary:
            root = Path(temporary).resolve()
            (root / 'README.md').write_text('# Home')
            window = open_markdown(None, directory=Directory(root), detached=True)
            self.assertEqual(window.viewer.current_path, root / 'README.md')
            self.assertEqual(window.viewer.editor.toPlainText(), '# Home')
            window.close()
            bare = MarkdownViewer()
            self.assertIsNone(bare.wiki)
            bare.close()

    def test_up_parent_landing_root_and_unsaved_cancel(self):
        with self.temporary_directory() as temporary:
            root = Path(temporary).resolve()
            home = root / 'README.md'
            home.write_text('# Home')
            folder = root / 'test'
            folder.mkdir()
            landing = folder / 'test.md'
            landing.write_text('# Apple')
            child = folder / 'child.md'
            child.write_text('# Child')
            viewer = MarkdownViewer(child, directory=root, allow_edit=True)
            self.assertTrue(viewer.wiki.up_button.isEnabled())
            self.assertFalse(viewer.wiki.up_button.icon().isNull())
            viewer.set_edit_mode('source')
            viewer.editor.insertPlainText('dirty')
            with patch.object(qt.QMessageBox, 'warning', return_value=qt.QMessageBox.StandardButton.Cancel):
                self.assertFalse(viewer.wiki.go_up())
            self.assertEqual(viewer.current_path, child)
            with patch.object(qt.QMessageBox, 'warning', return_value=qt.QMessageBox.StandardButton.Discard):
                viewer.wiki.up_button.click()
            self.assertEqual(viewer.current_path, landing)
            viewer.wiki.up_button.click()
            self.assertEqual(viewer.current_path, home)
            self.assertFalse(viewer.wiki.up_button.isEnabled())
            viewer.back_button.click()
            self.assertEqual(viewer.current_path, landing)
            viewer.forward_button.click()
            self.assertEqual(viewer.current_path, home)
            viewer.close()

    def test_percent_encoded_local_navigation_uses_literal_fallback(self):
        with self.temporary_directory() as temporary:
            root = Path(temporary).resolve() / 'base%20folder'
            root.mkdir()
            home, literal, decoded = root / 'Home.md', root / 'Two%20Words.md', root / 'Two Words.md'
            home.write_text('# Home')
            literal.write_text('# Literal')
            viewer = MarkdownViewer(home)
            from shiboken6 import isValid
            self.addCleanup(lambda: viewer.close() if isValid(viewer) else None)
            viewer.follow_link(qt.QUrl('Two%20Words.md#literal'))
            self.assertEqual(viewer.current_path, literal)
            viewer.open_document(home)
            absolute = qt.QUrl.fromLocalFile(str(decoded))
            viewer.follow_link(absolute)
            self.assertEqual(viewer.current_path, literal)
            preview = viewer.link_preview
            preview.show_link(absolute.toString(qt.QUrl.ComponentFormattingOption.FullyEncoded),
                              viewer.mapToGlobal(qt.QPoint(10, 10)))
            self.assertIn('Literal', preview.snippet.toPlainText())
            preview.hide()
            decoded.write_text('# Decoded')
            viewer.open_document(home)
            viewer.follow_link(qt.QUrl('Two%20Words.md#decoded'))
            self.assertEqual(viewer.current_path, decoded)
            viewer.open_document(home)
            viewer.follow_link(qt.QUrl('Two%2520Words.md'))
            self.assertEqual(viewer.current_path, literal)

    def test_relative_extensionless_pages_and_external_text_editor(self):
        with self.temporary_directory() as temporary:
            root = Path(temporary).resolve()
            folder = root / 'guide'
            folder.mkdir()
            page = folder / 'page.md'
            page.write_text('# Page')
            other = root / 'other.md'
            other.write_text('# Other')
            script = root / 'example.py'
            script.write_text('print("hello")')
            viewer = MarkdownViewer(page, directory=root)
            viewer.follow_link(qt.QUrl('../other'))
            self.assertEqual(viewer.current_path, other)
            viewer.back()
            history = list(viewer.history)
            with patch('commonUtils.ui.text_editor.open_text_file') as opened:
                viewer.follow_link(qt.QUrl('../example.py'))
                opened.assert_called_once_with(script, viewer.window())
            self.assertEqual(viewer.history, history)
            self.assertEqual(viewer.current_path, page)
            viewer.close()

    def test_standalone_linked_text_editor_preserves_close_veto(self):
        from commonUtils.ui.text_editor import open_text_file
        with self.temporary_directory() as temporary:
            path = Path(temporary) / 'script.py'
            path.write_text('print("original")')
            with patch.object(self.app, '_commonutils_open_text_file', None, create=True):
                window = open_text_file(path)
            self.assertEqual(window.editor.text.toPlainText(), 'print("original")')
            window.editor.text.insertPlainText('# change')
            with patch.object(qt.QMessageBox, 'question', return_value=qt.QMessageBox.StandardButton.Cancel):
                self.assertFalse(window.close())
            with patch.object(qt.QMessageBox, 'question', return_value=qt.QMessageBox.StandardButton.Discard):
                self.assertTrue(window.close())
            self.assertEqual(path.read_text(), 'print("original")')
