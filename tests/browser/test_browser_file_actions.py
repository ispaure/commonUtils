"""Default browser editing works across views and interoperates with file clipboards."""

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
from collections import deque
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
import time
import unittest
from commonUtils.tests.qt_test_case import QtTestCase
from unittest.mock import patch
from PySide6.QtTest import QTest
from commonUtils.ui import pyside as qt
from commonUtils.ui.file_browser import FileBrowser
from commonUtils.ui.file_browser.file_actions import clipboard_files, set_clipboard_files
from commonUtils.filesystem import BrowserAction


def _rename_failure_message(browser, old_path, new_path, mode, events):
    """Report only opaque path classes and flags, never paths or widget text."""
    def classify(path):
        if path is None:
            return 'none'
        return 'old' if path == old_path else 'new' if path == new_path else 'other'
    selected = browser.selected_object
    rows = browser.views.selected_rows()
    model_path = (Path(browser.model.filePath(rows[0])) if len(rows) == 1 else None)
    state = dict(mode=mode, preview_enabled=browser._preview_enabled(),
        selected_path=classify(getattr(selected, 'path', None)),
        model_path=classify(model_path) if len(rows) <= 1 else 'other',
        heading_matches_expected=browser.heading.text() == new_path.name,
        old_exists=old_path.exists(), new_exists=new_path.exists(),
        busy=browser.busy, folder_busy=browser.folder_busy,
        index_pending=bool(browser.folder_pending or browser._reconcile_pending
                           or browser.index_search.busy
                           or getattr(browser.views, '_column_selection_pending', False)),
        signals=list(events))
    return 'Renamed selection did not settle: ' + json.dumps(state, sort_keys=True)


from commonUtils.ui.desktop_actions import trash_label
TRASH = trash_label() + '…'

class BrowserFileActionTests(QtTestCase):
    def setUp(self):
        self.app = qt.QApplication.instance() or qt.QApplication([])
        self.temp = TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.file = self.root / 'Example.txt'; self.file.write_text('original')
        self.folder = self.root / 'Folder'; self.folder.mkdir()
        self.menus = []
        self.browser = FileBrowser(self.root, calculate_folder_sizes=False)
        self.browser.resize(1000, 700); self.browser.show(); self.browser.activateWindow()
        self.warning = patch.object(qt.QMessageBox, 'warning', return_value=qt.QMessageBox.StandardButton.Ok).start()
        self.addCleanup(patch.stopall)
        self.addCleanup(self.cleanup)
        qt.QApplication.clipboard().clear()
        from commonUtils.ui.file_browser.link_actions import cancel_source
        cancel_source()
        self.wait()

    def cleanup(self):
        qt.QApplication.clipboard().clear()
        from commonUtils.ui.file_browser.link_actions import cancel_source
        cancel_source()
        self.browser.close(); self.wait(); self.app.processEvents()

    def wait(self):
        deadline = time.monotonic() + 5
        while self.browser.busy or self.browser.views.cover_busy or self.browser.file_actions.busy:
            self.assertLess(time.monotonic(), deadline)
            self.app.processEvents(); time.sleep(.005)
        self.app.processEvents()

    def index(self, path):
        return self.browser.model.index(str(path))

    def select(self, path):
        self.browser.tree.selectionModel().setCurrentIndex(self.index(path),
            qt.QItemSelectionModel.SelectionFlag.ClearAndSelect | qt.QItemSelectionModel.SelectionFlag.Rows)
        self.wait()

    def menu(self, path=None, **kwargs):
        menu = self.browser.context_menu_for(self.index(path) if path else qt.QModelIndex(), **kwargs)
        self.addCleanup(menu.deleteLater)
        self.menus.append(menu)
        return {action.text(): action for action in menu.actions() if not action.isSeparator()}

    def links(self, path=None, **kwargs):
        submenu = self.menu(path, **kwargs)['Make Link'].menu()
        return {action.text(): action for action in submenu.actions() if not action.isSeparator()}

    def test_drag_start_exports_selected_local_paths_without_removing_rows(self):
        from types import SimpleNamespace
        self.select(self.file)
        view = self.browser.tree
        point = view.visualRect(self.index(self.file)).center()
        controller = self.browser.file_actions.drag_drop
        press = SimpleNamespace(type=lambda: qt.QEvent.Type.MouseButtonPress,
            button=lambda: qt.Qt.MouseButton.LeftButton, position=lambda: qt.QPointF(point))
        controller.eventFilter(view.viewport(), press)
        move = SimpleNamespace(type=lambda: qt.QEvent.Type.MouseMove,
            buttons=lambda: qt.Qt.MouseButton.LeftButton,
            position=lambda: qt.QPointF(point + qt.QPoint(qt.QApplication.startDragDistance() + 5, 0)))
        with patch.object(qt, 'QDrag') as drag:
            self.assertTrue(controller.eventFilter(view.viewport(), move))
            mime = drag.return_value.setMimeData.call_args.args[0]
            self.assertEqual([Path(url.toLocalFile()) for url in mime.urls()], [self.file])
            drag.return_value.exec.assert_called_once()
        self.assertTrue(self.file.exists())

    def test_internal_drop_moves_through_worker_without_touching_clipboard(self):
        from commonUtils.ui.file_browser.drag_drop import MIME, SESSION
        set_clipboard_files([self.file], move=False)
        before = clipboard_files()
        mime = qt.QMimeData()
        mime.setUrls([qt.QUrl.fromLocalFile(str(self.file))])
        mime.setData(MIME, SESSION)
        view = self.browser.tree
        point = view.visualRect(self.index(self.folder)).center()
        event = qt.QDropEvent(qt.QPointF(point), qt.Qt.DropAction.CopyAction | qt.Qt.DropAction.MoveAction,
                             mime, qt.Qt.MouseButton.LeftButton, qt.Qt.KeyboardModifier.NoModifier)
        self.assertTrue(self.browser.file_actions.drag_drop.eventFilter(view.viewport(), event))
        self.assertTrue(event.isAccepted())
        self.assertEqual(event.dropAction(), qt.Qt.DropAction.MoveAction)
        self.wait()
        self.assertFalse(self.file.exists())
        self.assertEqual((self.folder / self.file.name).read_text(), 'original')
        self.assertEqual(clipboard_files(), before)

    def test_external_drop_copies_and_rejects_nonlocal_urls(self):
        mime = qt.QMimeData()
        mime.setUrls([qt.QUrl.fromLocalFile(str(self.file))])
        view = self.browser.tree
        point = view.visualRect(self.index(self.folder)).center()
        event = qt.QDropEvent(qt.QPointF(point), qt.Qt.DropAction.CopyAction | qt.Qt.DropAction.MoveAction,
                             mime, qt.Qt.MouseButton.LeftButton, qt.Qt.KeyboardModifier.NoModifier)
        self.browser.file_actions.drag_drop.eventFilter(view.viewport(), event)
        self.assertEqual(event.dropAction(), qt.Qt.DropAction.CopyAction)
        self.wait()
        self.assertTrue(self.file.exists())
        self.assertEqual((self.folder / self.file.name).read_text(), 'original')
        mime.setUrls([qt.QUrl('https://example.com/file')])
        rejected = qt.QDropEvent(qt.QPointF(point), qt.Qt.DropAction.CopyAction, mime,
                                qt.Qt.MouseButton.LeftButton, qt.Qt.KeyboardModifier.NoModifier)
        self.browser.file_actions.drag_drop.eventFilter(view.viewport(), rejected)
        self.assertFalse(rejected.isAccepted())

    def test_pick_and_drop_links_are_default_actions_and_preserve_clipboard(self):
        from commonUtils.ui.file_browser.link_actions import picked_source
        set_clipboard_files([self.folder])
        self.select(self.file)
        self.links(self.file)[f'Use “{self.file.name}” as Link Source'].trigger()
        self.assertEqual(picked_source(), self.file.resolve())
        self.assertEqual(clipboard_files()[0], (self.folder,))
        choices = self.links(directory=self.folder)
        self.assertIn(f'Link to “{self.file.name}” Here', choices)
        self.assertFalse(choices[f'Link to “{self.file.name}” Here'].isEnabled())
        self.assertIn('Symbolic Link', choices)
        choices['Hard Link'].trigger()
        self.wait()
        self.assertTrue(os.path.samefile(self.folder / self.file.name, self.file))
        self.assertEqual(picked_source(), self.file.resolve())
        choices['Clear Link Source'].trigger()
        self.assertIsNone(picked_source())
        self.assertNotIn('Make Link', self.menu(directory=self.folder))

    def test_folder_link_menu_offers_symbolic_and_never_hard_link(self):
        self.select(self.folder)
        self.links(self.folder)[f'Use “{self.folder.name}” as Link Source'].trigger()
        choices = set(self.links())
        self.assertIn('Symbolic Link', choices)
        self.assertNotIn('Hard Link', choices)
        self.assertEqual('Junction' in choices, os.name == 'nt')

    def editor(self):
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            self.app.processEvents()
            editors = [editor for editor in self.browser.views.findChildren(qt.QLineEdit) if editor.isVisible()]
            if len(editors) == 1:
                editor = editors[0]
                length = editor.property('filename_basename_length')
                if (editor.hasFocus() and editor.selectionStart() == 0
                        and len(editor.selectedText().encode('utf-16-le')) // 2 == length):
                    return editor
            time.sleep(.005)
        self.fail('Filename editor did not finish focusing and selecting its basename')

    def test_paste_is_on_folders_and_empty_space_and_rename_requires_single_selection(self):
        self.select(self.file)
        file_menu = self.menu(self.file)
        self.assertNotIn('Paste', file_menu)
        self.assertTrue(file_menu['Rename'].isEnabled())
        self.assertFalse(self.menu(self.folder)['Paste'].isEnabled())
        self.assertFalse(self.menu()['Paste'].isEnabled())
        set_clipboard_files([self.file])
        self.assertTrue(self.menu(self.folder)['Paste'].isEnabled())
        self.assertTrue(self.menu()['Paste'].isEnabled())
        self.browser.tree.selectionModel().select(self.index(self.folder), qt.QItemSelectionModel.SelectionFlag.Select |
                                                 qt.QItemSelectionModel.SelectionFlag.Rows)
        self.assertFalse(self.menu(self.file)['Rename'].isEnabled())

    def test_platform_keys_open_parent_and_leave_editors_alone(self):
        for platform, modifier in (('darwin', qt.Qt.KeyboardModifier.ControlModifier),
                                   ('win32', qt.Qt.KeyboardModifier.NoModifier),
                                   ('linux', qt.Qt.KeyboardModifier.NoModifier)):
            self.browser.keyboard.platform = platform
            self.browser.navigate(self.root); self.wait()
            self.select(self.folder)
            self.browser.tree.setFocus()
            QTest.keyClick(self.browser.tree, qt.Qt.Key.Key_Down if platform == 'darwin'
                           else qt.Qt.Key.Key_Return, modifier)
            self.wait()
            self.assertEqual(self.browser.navigation.directory, self.folder)
            key = qt.Qt.Key.Key_Backspace if platform == 'win32' else qt.Qt.Key.Key_Up
            up_modifier = modifier if platform != 'linux' else qt.Qt.KeyboardModifier.AltModifier
            QTest.keyClick(self.browser.tree, key, up_modifier); self.wait()
            self.assertEqual(self.browser.navigation.directory, self.root)
        self.browser.keyboard.platform = 'darwin'
        self.select(self.file); self.browser.tree.setFocus()
        QTest.keyClick(self.browser.tree, qt.Qt.Key.Key_Return)
        editor = self.editor()
        editor.setText('Renamed.txt')
        QTest.keyClick(editor, qt.Qt.Key.Key_Return); self.wait()
        self.assertTrue((self.root / 'Renamed.txt').exists())
        self.browser.open_search()
        self.browser.search_bar.setText('abc')
        QTest.keyClick(self.browser.search_bar, qt.Qt.Key.Key_Backspace)
        self.assertEqual(self.browser.search_bar.text(), 'ab')

    def test_trash_action_removes_selected_folder_only_after_confirmation(self):
        child = self.folder / 'child.txt'; child.write_text('contents')
        self.select(self.folder)
        label = TRASH
        with patch.object(self.browser.file_actions, '_confirm_removal', return_value=False), \
                patch.object(self.browser.file_actions, '_system_trash') as trash:
            self.menu(self.folder)[label].trigger()
            trash.assert_not_called()
        kept = self.root / '.test-trash'
        def move(path):
            path.rename(kept)
            return True
        with patch.object(self.browser.file_actions, '_confirm_removal', return_value=True), \
                patch.object(self.browser.file_actions, '_system_trash', side_effect=move):
            self.menu(self.folder)[label].trigger(); self.wait()
        self.assertFalse(self.folder.exists())
        self.assertEqual((kept / 'child.txt').read_text(), 'contents')

    def test_unavailable_trash_keeps_items_without_automatic_permanent_delete(self):
        self.select(self.file)
        with patch.object(self.browser.file_actions, '_confirm_removal', return_value=True) as confirm, \
                patch.object(self.browser.file_actions, '_system_trash', return_value=False), \
                patch.object(qt.QMessageBox, 'exec', return_value=0):
            self.menu(self.file)[TRASH].trigger(); self.wait()
        self.assertEqual(self.file.read_text(), 'original')
        self.assertEqual(confirm.call_count, 1)

    def test_delete_key_in_search_field_edits_text_instead_of_files(self):
        self.select(self.file)
        self.browser.open_search()
        self.browser.search_bar.setText('abc')
        self.browser.search_bar.setFocus(); self.app.processEvents()
        self.browser.search_bar.setCursorPosition(1)
        with patch.object(self.browser.file_actions, 'delete') as delete:
            QTest.keyClick(self.browser.search_bar, qt.Qt.Key.Key_Delete)
            self.assertEqual(self.browser.search_bar.text(), 'ac')
            delete.assert_not_called()

    def test_removal_dialog_defaults_to_cancel_and_removed_cut_items_are_pruned(self):
        from commonUtils.filesystem.removal import removal_plan
        plan = removal_plan([self.file])
        inspected = []
        def cancel_dialog():
            dialog = self.app.activeModalWidget()
            inspected.append(dialog.informativeText())
            self.assertEqual(dialog.defaultButton().text().replace('&', ''), 'Cancel')
            dialog.defaultButton().click()
        qt.QTimer.singleShot(0, cancel_dialog)
        self.assertFalse(self.browser.file_actions._confirm_removal(plan))
        self.assertIn('network drives', inspected[0])
        self.select(self.file)
        set_clipboard_files([self.file, self.folder], move=True)
        def move(path):
            path.rename(self.root / '.test-trash-file')
            return True
        with patch.object(self.browser.file_actions, '_confirm_removal', return_value=True), \
                patch.object(self.browser.file_actions, '_system_trash', side_effect=move):
            self.menu(self.file)[TRASH].trigger(); self.wait()
        self.assertEqual(clipboard_files()[0], (self.folder,))

    def test_copy_paste_and_cut_use_whole_selection_and_clear_only_successful_cut(self):
        self.select(self.file)
        self.menu(self.file)['Copy'].trigger()
        paths, move, marker = clipboard_files()
        self.assertEqual(paths, (self.file,)); self.assertFalse(move)
        self.menu(self.folder)['Paste'].trigger(); self.wait()
        self.assertEqual((self.folder / self.file.name).read_text(), 'original')
        self.assertTrue(self.file.exists())
        self.menu(self.file)['Cut'].trigger()
        self.assertTrue(clipboard_files()[1])
        self.menu(self.folder)['Paste'].trigger(); self.wait()
        self.assertFalse(self.file.exists())
        self.assertEqual((self.folder / 'Example copy.txt').read_text(), 'original')
        self.assertEqual(clipboard_files()[0], ())

    def test_native_local_url_clipboard_pastes_to_empty_background_without_touching_selection(self):
        external = self.root / 'external'; external.mkdir()
        path = external / '日本語.txt'; path.write_text('native clipboard')
        mime = qt.QMimeData(); mime.setUrls([qt.QUrl.fromLocalFile(str(path))])
        qt.QApplication.clipboard().setMimeData(mime)
        self.select(self.file)
        self.menu()['Paste'].trigger(); self.wait()
        self.assertEqual((self.root / path.name).read_text(), 'native clipboard')
        self.assertEqual(self.file.read_text(), 'original')

    def test_cut_completion_does_not_clear_a_new_clipboard_request(self):
        from commonUtils.ui.file_browser import file_actions as module
        entered, release = Event(), Event()
        original = module.transfer_paths
        def delayed(*args, **kwargs):
            entered.set(); release.wait(5)
            return original(*args, **kwargs)
        set_clipboard_files([self.file], move=True)
        with patch.object(module, 'transfer_paths', delayed):
            self.browser.file_actions.paste(self.folder)
            deadline = time.monotonic() + 5
            while not entered.is_set():
                self.assertLess(time.monotonic(), deadline)
                self.app.processEvents(); time.sleep(.005)
            set_clipboard_files([self.folder])
            release.set(); self.wait()
        self.assertEqual(clipboard_files()[0], (self.folder,))
        self.assertFalse(clipboard_files()[1])

    def test_cut_failure_keeps_unmoved_clipboard_paths(self):
        missing = self.root / 'missing'
        set_clipboard_files([self.file, missing], move=True)
        self.browser.file_actions.paste(self.folder); self.wait()
        self.assertEqual(clipboard_files()[0], (missing,))
        self.assertTrue(clipboard_files()[1])
        self.warning.assert_called_once()
        self.assertTrue((self.folder / self.file.name).exists())

    def test_rename_from_menu_edits_basename_in_place_in_every_view(self):
        events = deque(maxlen=64)
        observed_at = time.monotonic()
        def observe(signal, name):
            def record(*args):
                # Never inspect a model or pump events from a signal observer.
                events.append((name, round(time.monotonic() - observed_at, 4)))
            signal.connect(record)
            self.addCleanup(signal.disconnect, record)
        observe(self.browser.model.fileRenamed, 'fileRenamed')
        observe(self.browser.model.dataChanged, 'dataChanged')
        observe(self.browser.model.rowsRemoved, 'rowsRemoved')
        observe(self.browser.model.rowsInserted, 'rowsInserted')
        observe(self.browser.views.selection_changed, 'viewSelection')
        for index, view in enumerate(self.browser.views.navigation_views):
            observe(view.selectionModel().selectionChanged, f'selection{index}')
            observe(view.selectionModel().currentChanged, f'current{index}')
        path = self.file
        for mode in (0, 1, 2):
            self.browser.view_selector.setCurrentIndex(mode); self.app.processEvents()
            self.menu(path)['Rename'].trigger()
            editor = self.editor()
            self.assertEqual(editor.selectedText(), path.stem)
            next_path = path.with_name(f'Renamed-{mode}.txt')
            QTest.keyClicks(editor, f'Renamed-{mode}')
            QTest.keyClick(editor, qt.Qt.Key.Key_Return); self.wait()
            self.assertFalse(path.exists()); self.assertEqual(next_path.read_text(), 'original')
            # QFileSystemModel publishes the renamed row and selection asynchronously.
            waiting_at = time.monotonic()
            def failure_message():
                # wait_until evaluates messages each poll. Inspect native state
                # only after its unchanged default5s deadline has elapsed.
                if time.monotonic() - waiting_at < 5:
                    return 'Renamed selection did not settle'
                return _rename_failure_message(self.browser, path, next_path, mode, events)
            self.wait_until(lambda: self.browser.selected_object is not None and
                            self.browser.selected_object.path == next_path and
                            self.browser.heading.text() == next_path.name,
                            message=failure_message)
            self.assertEqual(self.browser.selected_object.path, next_path)
            self.assertEqual(self.browser.heading.text(), next_path.name)
            path = next_path
        self.warning.assert_not_called()

    def test_rename_selection_survives_filesystem_row_replacement(self):
        self.wait_until(lambda: self.index(self.file).isValid() and self.index(self.folder).isValid())
        self.browser.view_selector.setCurrentIndex(1)
        self.menu(self.file)['Rename'].trigger()
        editor = self.editor()
        QTest.keyClicks(editor, 'Renamed')
        QTest.keyClick(editor, qt.Qt.Key.Key_Return)
        target = self.root / 'Renamed.txt'
        def renamed_row_visible():
            rows = self.browser.views.selected_rows()
            return (getattr(self.browser.selected_object, 'path', None) == target
                    and len(rows) == 1 and Path(self.browser.model.filePath(rows[0])) == target)

        self.wait_until(renamed_row_visible)
        selected = qt.QPersistentModelIndex(self.browser.views.selected_rows()[0])

        # Simulate a stale directory listing dropping the renamed row, followed
        # by the next listing reinserting it under the new name.
        with TemporaryDirectory() as outside:
            parked = Path(outside) / target.name
            model = self.browser.model
            target.rename(parked)
            # Exercise the turn where Qt has cleared the selection but its
            # filesystem row is still valid.
            actions = self.browser.file_actions
            pending = actions._rename_selection
            self.assertIsNotNone(pending)
            self.browser.views.currentWidget().clearSelection()
            self.assertTrue(selected.isValid())
            actions._discard_deselected_rename(pending)
            self.assertIs(actions._rename_selection, pending)
            model.setRootPath(outside)
            model.setRootPath(str(self.root))
            self.wait_until(lambda: not selected.isValid())
            self.assertIsNotNone(self.browser.file_actions._rename_selection)
            parked.rename(target)
            model.setRootPath(outside)
            model.setRootPath(str(self.root))
            self.wait_until(lambda: self.browser.heading.text() == target.name,
                            message=lambda: (f'Renamed file still exists: {target.is_file()}, '
                                             f'replacement index available: {self.index(target).isValid()}, '
                                             f'pending selection: {self.browser.file_actions._rename_selection is not None}'))

        self.assertEqual(self.browser.selected_object.path, target)

    def test_f2_and_slow_second_click_rename_but_double_click_opens(self):
        self.select(self.file)
        self.browser.tree.setFocus()
        QTest.keyClick(self.browser.tree, qt.Qt.Key.Key_F2)
        editor = self.editor()
        QTest.keyClick(editor, qt.Qt.Key.Key_Escape)
        self.assertTrue(self.file.exists())
        index = self.index(self.file)
        point = self.browser.tree.visualRect(index).center()
        QTest.mouseClick(self.browser.tree.viewport(), qt.Qt.MouseButton.LeftButton, pos=point)
        QTest.qWait(self.app.doubleClickInterval() + 50)
        QTest.mouseClick(self.browser.tree.viewport(), qt.Qt.MouseButton.LeftButton, pos=point)
        QTest.qWait(self.app.doubleClickInterval() + 50)
        editor = self.editor(); QTest.keyClick(editor, qt.Qt.Key.Key_Escape)
        with patch('commonUtils.ui.desktop_actions.open_default') as opened:
            QTest.mouseDClick(self.browser.tree.viewport(), qt.Qt.MouseButton.LeftButton, pos=point)
            self.app.processEvents(); opened.assert_called_once_with(self.file)
        self.assertFalse(any(editor.isVisible() for editor in self.browser.views.findChildren(qt.QLineEdit)))

    def test_rename_invalid_and_existing_names_preserves_files(self):
        other = self.root / 'Other.txt'; other.write_text('existing')
        index = self.index(self.file)
        for name in ('../outside.txt', '', other.name):
            self.assertFalse(self.browser.model.setData(index, name))
            self.assertEqual(self.file.read_text(), 'original')
            self.assertEqual(other.read_text(), 'existing')
        self.assertEqual(self.warning.call_count, 3)
        self.assertTrue(self.browser.model.setData(index, 'EXAMPLE.txt'))
        self.assertEqual((self.root / 'EXAMPLE.txt').read_text(), 'original')

    def test_editor_copy_shortcut_copies_text_and_browser_copy_copies_files(self):
        self.select(self.file)
        self.browser.tree.setFocus()
        QTest.keySequence(self.browser.tree, qt.QKeySequence(qt.QKeySequence.StandardKey.Copy))
        self.assertEqual(clipboard_files()[0], (self.file,))
        QTest.keyClick(self.browser.tree, qt.Qt.Key.Key_F2)
        editor = self.editor()
        QTest.keySequence(editor, qt.QKeySequence(qt.QKeySequence.StandardKey.Copy))
        self.assertEqual(qt.QApplication.clipboard().text(), self.file.stem)
        self.assertEqual(clipboard_files()[0], ())
        QTest.keyClick(editor, qt.Qt.Key.Key_Escape)

    def test_menu_orders_rename_tools_and_feature_groups_consistently(self):
        def provider(item, context):
            return (BrowserAction('bulk', 'Bulk Rename…', lambda context: None, category='rename', order=10),
                    BrowserAction('zip', 'Create ZIP', lambda context: None, source='Archives', order=50),
                    BrowserAction('compress', 'Compress Comics', lambda context: None, source='Comics', order=20),
                    BrowserAction('metadata', 'Edit Metadata', lambda context: None, source='Comics', order=10))
        self.browser.action_providers = (provider,)
        self.select(self.file)
        menu = self.browser.context_menu_for(self.index(self.file)); self.addCleanup(menu.deleteLater)
        from commonUtils.ui.menus import action_titles
        labels = action_titles(menu)
        self.assertEqual(labels[:10], ['Open in Default App', '---', 'Cut', 'Copy', 'Copy Path', '---',
                                       'Rename', 'Bulk Rename…', 'Make Link ▸', TRASH])
        # Feature tools sit under their feature's heading, in contribution order.
        self.assertEqual(labels[10:17], ['---', '# Comics', 'Edit Metadata', 'Compress Comics',
                                         '---', '# Archives', 'Create ZIP'])
        self.assertEqual(labels[-2:], ['---', labels[-1]])
        self.assertTrue(labels[-1].startswith('Reveal in '))

    def test_empty_space_menu_acts_on_the_viewed_folder(self):
        from commonUtils.ui.menus import action_titles
        menu = self.browser.context_menu_for(qt.QModelIndex(), directory=self.folder)
        self.addCleanup(menu.deleteLater)
        labels = action_titles(menu)
        self.assertEqual(labels[:3], ['Paste', '---', 'Refresh'])
        self.assertTrue(labels[3].startswith('Reveal in '))
        self.assertEqual(len(labels), 4)

    def test_menu_groups_skip_empty_groups_and_head_titled_ones(self):
        from commonUtils.ui.menus import action_titles, copy_actions, is_header, menu_group
        menu = qt.QMenu(); self.addCleanup(menu.deleteLater)
        with menu_group(menu):
            menu.addAction('Open')
        with menu_group(menu, 'Nothing'):
            pass
        with menu_group(menu, 'Tools'):
            menu.addAction('Run')
        self.assertEqual(action_titles(menu), ['Open', '---', '# Tools', 'Run'])
        header = menu.actions()[2]
        self.assertTrue(is_header(header))
        self.assertFalse(header.isEnabled())
        self.assertTrue(header.font().bold())
        mirror = qt.QMenu(); self.addCleanup(mirror.deleteLater)
        copy_actions(menu, mirror)
        self.assertEqual(action_titles(mirror), action_titles(menu))
        self.assertIsNot(mirror.actions()[2], header)

    def test_close_during_transfer_waits_for_current_item_and_cancels_remaining(self):
        from commonUtils.ui.file_browser import file_actions as module
        entered, release = Event(), Event()
        original = module.transfer_paths
        def delayed(*args, **kwargs):
            entered.set(); release.wait(5)
            return original(*args, **kwargs)
        set_clipboard_files([self.file])
        with patch.object(module, 'transfer_paths', delayed):
            self.browser.file_actions.paste(self.folder)
            deadline = time.monotonic() + 5
            while not entered.is_set():
                self.assertLess(time.monotonic(), deadline)
                self.app.processEvents(); time.sleep(.005)
            self.browser.close()
            self.assertTrue(self.browser.file_actions.busy)
            self.assertTrue(self.browser.file_actions.task.cancelled.is_set())
            self.assertTrue(self.browser.isHidden())
            release.set(); self.wait()
        self.assertFalse((self.folder / self.file.name).exists())
        self.assertTrue(self.file.exists())

    def test_native_gnome_cut_clipboard_without_uri_list_and_alias_paths_moves_correctly(self):
        alias = self.root / 'Alias'; alias.symlink_to(self.root, target_is_directory=True)
        source = alias / self.file.name
        mime = qt.QMimeData()
        uri = qt.QUrl.fromLocalFile(str(source)).toString(qt.QUrl.ComponentFormattingOption.FullyEncoded)
        mime.setData('x-special/gnome-copied-files', f'cut\n{uri}'.encode())
        qt.QApplication.clipboard().setMimeData(mime)
        self.browser.file_actions.paste(self.folder); self.wait()
        self.assertFalse(self.file.exists())
        self.assertEqual((self.folder / self.file.name).read_text(), 'original')
        self.assertEqual(clipboard_files()[0], ())

    def test_empty_column_background_targets_its_folder_even_with_a_deeper_selection(self):
        self.browser.view_selector.setCurrentIndex(2)
        columns = self.browser.views.columns
        columns.selectionModel().setCurrentIndex(self.index(self.folder),
            qt.QItemSelectionModel.SelectionFlag.ClearAndSelect)
        self.wait()
        self.assertEqual(self.browser.views.browsing_directory(), self.folder)
        root_column = next(child for child in columns.findChildren(qt.QListView)
                           if child.isVisible() and child.rootIndex() == self.index(self.root))
        point = qt.QPoint(10, root_column.viewport().height() - 10)
        self.assertFalse(root_column.indexAt(point).isValid())
        requested = []
        self.browser.views.context_requested.disconnect(self.browser._context_menu)
        self.browser.views.context_requested.connect(requested.append)
        root_column.customContextMenuRequested.emit(point)
        self.assertFalse(requested[-1].isValid())
        self.assertEqual(self.browser.views.context_directory, self.root)
        set_clipboard_files([self.file])
        self.menu(directory=self.browser.views.context_directory)['Paste'].trigger(); self.wait()
        self.assertEqual((self.root / 'Example copy.txt').read_text(), 'original')
        self.assertFalse((self.folder / self.file.name).exists())

    def test_right_click_other_columns_and_copy_selected_row_operate_on_filename(self):
        date = self.index(self.file).siblingAtColumn(3)
        point = self.browser.tree.visualRect(date).center()
        QTest.mouseClick(self.browser.tree.viewport(), qt.Qt.MouseButton.LeftButton, pos=point)
        self.wait()
        self.assertEqual(tuple(item.path for item in self.browser.selected_objects()), (self.file,))
        self.browser.tree.setFocus()
        QTest.keySequence(self.browser.tree, qt.QKeySequence(qt.QKeySequence.StandardKey.Copy))
        self.assertEqual(clipboard_files()[0], (self.file,))
        menu = self.browser.context_menu_for(date); self.addCleanup(menu.deleteLater)
        next(action for action in menu.actions() if action.text() == 'Rename').trigger()
        editor = self.editor()
        self.assertEqual(editor.selectedText(), self.file.stem)
        QTest.keyClick(editor, qt.Qt.Key.Key_Escape)
        self.browser.view_selector.setCurrentIndex(1); self.app.processEvents()
        proxy = self.browser.views.covers.mapFromSource(self.index(self.file))
        menu = self.browser.context_menu_for(proxy); self.addCleanup(menu.deleteLater)
        self.assertIn('Rename', [action.text() for action in menu.actions()])

    def test_inline_unicode_basename_selection_preserves_extension_when_typing(self):
        path = self.root / '😀日本語.txt'; path.write_text('unicode')
        self.wait_for_visible_file(path)
        self.menu(path)['Rename'].trigger()
        editor = self.editor()
        self.assertEqual(editor.selectedText(), path.stem)
        editor.insert('Renamed')
        self.assertEqual(editor.text(), 'Renamed.txt')
        QTest.keyClick(editor, qt.Qt.Key.Key_Return); self.wait()
        self.assertFalse(path.exists())
        self.assertEqual((self.root / 'Renamed.txt').read_text(), 'unicode')

    def wait_for_visible_file(self, path):
        deadline = time.monotonic() + 5
        model = self.browser.model
        # The tree owns proxy indexes; QFileSystemModel requires its own parent.
        root = model.index(str(self.root))
        while path not in {Path(model.filePath(model.index(row, 0, root))) for row in range(model.rowCount(root))}:
            self.assertLess(time.monotonic(), deadline)
            self.app.processEvents(); time.sleep(.005)
        QTest.qWait(20)

    def test_open_menu_rename_keeps_its_item_when_new_files_reorder_rows(self):
        self.wait_for_visible_file(self.file)
        actions = self.menu(self.file)
        other = self.root / 'AAAA-first.txt'; other.write_text('new first row')
        self.wait_for_visible_file(other)
        actions['Rename'].trigger()
        editor = self.editor()
        self.assertEqual(editor.text(), self.file.name)
        editor.insert('Renamed')
        QTest.keyClick(editor, qt.Qt.Key.Key_Return); self.wait()
        self.assertEqual((self.root / 'Renamed.txt').read_text(), 'original')
        self.assertEqual(other.read_text(), 'new first row')
