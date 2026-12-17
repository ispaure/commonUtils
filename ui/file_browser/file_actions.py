"""Default clipboard and inline-rename actions for every reusable browser."""

# ----------------------------------------------------------------------------------------------------------------------
# AUTHORSHIP INFORMATION - THIS FILE BELONGS TO MARC-ANDRE VOYER HELPER FUNCTIONS CODEBASE

__author__ = 'Marc-André Voyer'
__copyright__ = 'Copyright (C) 2020-2026, Marc-André Voyer'
__license__ = "MIT License"
__maintainer__ = 'Marc-André Voyer'
__email__ = 'marcandre.voyer@gmail.com'
__status__ = 'Production'

# ----------------------------------------------------------------------------------------------------------------------

from os.path import samestat
from pathlib import Path
from uuid import uuid4
from .. import pyside as qt
from ..tasks.operation_progress import OperationProgress
from ...filesystem.transfers import transfer_paths
from .trash_actions import TrashActionsMixin

OPERATION_MIME = 'application/x-commonutils-file-operation'
WINDOWS_EFFECT_MIME = 'application/x-qt-windows-mime;value="Preferred DropEffect"'


def clipboard_files():
    mime = qt.QApplication.clipboard().mimeData()
    if mime is None:
        return (), False, b''
    paths = tuple(dict.fromkeys(Path(url.toLocalFile()) for url in mime.urls() if url.isLocalFile()))
    marker = bytes(mime.data(OPERATION_MIME))
    gnome = bytes(mime.data('x-special/gnome-copied-files'))
    if not paths and gnome.startswith((b'cut\n', b'copy\n')):
        urls = [qt.QUrl.fromEncoded(line) for line in gnome.splitlines()[1:]]
        paths = tuple(dict.fromkeys(Path(url.toLocalFile()) for url in urls if url.isLocalFile()))
    move = (marker.startswith(b'move:') or gnome.startswith(b'cut\n')
            or bytes(mime.data(WINDOWS_EFFECT_MIME))[:4] == (2).to_bytes(4, 'little'))
    return paths, move, marker


def set_clipboard_files(paths, move=False):
    mime = qt.QMimeData()
    urls = [qt.QUrl.fromLocalFile(str(Path(path).absolute())) for path in paths]
    mime.setUrls(urls)
    mime.setData(OPERATION_MIME, f'{"move" if move else "copy"}:{uuid4()}'.encode())
    mime.setData('x-special/gnome-copied-files', ('cut\n' if move else 'copy\n').encode() +
                 '\n'.join(url.toString(qt.QUrl.ComponentFormattingOption.FullyEncoded) for url in urls).encode())
    mime.setData(WINDOWS_EFFECT_MIME, (2 if move else 1).to_bytes(4, 'little'))
    qt.QApplication.clipboard().setMimeData(mime)


def prune_cut_clipboard(completed, *, expected=None):
    """Remove successfully moved/deleted sources from an unchanged cut request."""
    current = clipboard_files()
    paths, move, marker = current
    if not move or (expected is not None and current != expected):
        return
    def retained(path):
        canonical = path.parent.resolve() / path.name
        return not any(canonical == source or source in canonical.parents for source in completed)
    remaining = tuple(path for path in paths if retained(path))
    if remaining == paths:
        return
    if remaining:
        set_clipboard_files(remaining, move=True)
    else:
        qt.QApplication.clipboard().clear()


class FileActions(TrashActionsMixin, qt.QObject):
    def __init__(self, browser):
        super().__init__(browser)
        self.browser = browser
        self.task = OperationProgress(browser)
        browser.layout().addWidget(self.task)
        self.task.completed.connect(self._completed)
        from .drag_drop import FileDragDrop
        self.drag_drop = FileDragDrop(self)
        self.shortcuts = []
        for key, callback in ((qt.QKeySequence.StandardKey.Copy, lambda: self.copy(browser.selected_objects())),
                              (qt.QKeySequence.StandardKey.Cut, lambda: self.copy(browser.selected_objects(), move=True)),
                              (qt.QKeySequence.StandardKey.Paste, self.paste_current)):
            shortcut = qt.QShortcut(qt.QKeySequence(key), browser)
            shortcut.setContext(qt.Qt.ShortcutContext.WidgetWithChildrenShortcut)
            shortcut.activated.connect(lambda callback=callback: browser._run(callback))
            self.shortcuts.append(shortcut)
        rename = qt.QShortcut(qt.QKeySequence(qt.Qt.Key.Key_F2), browser)
        rename.setContext(qt.Qt.ShortcutContext.WidgetWithChildrenShortcut)
        rename.activated.connect(self.rename_selected)
        self.shortcuts.append(rename)
        delete = qt.QShortcut(qt.QKeySequence(qt.QKeySequence.StandardKey.Delete), browser)
        delete.setContext(qt.Qt.ShortcutContext.WidgetWithChildrenShortcut)
        delete.activated.connect(self.delete_selected)
        def update_delete_focus(old, current):
            delete.setEnabled(not isinstance(current, (qt.QLineEdit, qt.QTextEdit, qt.QPlainTextEdit)))
        qt.QApplication.instance().focusChanged.connect(update_delete_focus)
        update_delete_focus(None, qt.QApplication.focusWidget())
        self.destroyed.connect(lambda: qt.QApplication.instance().focusChanged.disconnect(update_delete_focus))
        self.shortcuts.append(delete)
        browser.model.edit_failed.connect(self._error)
        self._rename_selection = None
        browser.model.fileRenamed.connect(self._renamed)
        browser.model.rowsInserted.connect(self._rename_rows_inserted)
        browser.views.selection_changed.connect(self._rename_selection_changed)

    @property
    def busy(self):
        return self.task.busy

    def copy(self, selection, move=False):
        if selection and not self.browser.stopping and (not move or not self.busy):
            set_clipboard_files([item.path for item in selection], move)

    def rename_selected(self):
        if self.browser.index_search.active:
            paths = self.browser.index_search.selected_paths()
            if len(paths) == 1:
                self.rename(self.browser.model.index(str(paths[0])))
            return
        selection = self.browser.views.selected_rows()
        if len(selection) == 1:
            self.rename(selection[0])

    def rename(self, index):
        if not self.busy and not self.browser.stopping and index.isValid():
            if self.browser.index_search.active:
                self.browser.index_search.show_in_browser(self.browser.model.filePath(index))
            path = Path(self.browser.model.filePath(index))
            def edit():
                if self.browser.stopping or not (path.exists() or path.is_symlink()):
                    return
                current = self.browser.model.index(str(path))
                if current.isValid():
                    self.browser.views.edit_name(current)
            qt.QTimer.singleShot(0, self.browser, edit)

    def paste_current(self):
        self.paste(self.browser.views.browsing_directory())

    def paste(self, directory):
        if self.busy or self.browser.stopping or directory is None:
            return
        paths, move, marker = clipboard_files()
        if not paths:
            return
        self.transfer(paths, directory, move=move, clipboard_request=(paths, move, marker))

    def transfer(self, paths, directory, *, move=False, clipboard_request=None):
        if self.busy or self.browser.stopping or not paths or directory is None:
            return
        paths, directory = tuple(Path(path) for path in paths), Path(directory)
        self.clipboard_request = clipboard_request
        self.transfer_request = paths, move
        self._operation_kind = 'transfer'
        self.destination = directory
        self.browser.model.setReadOnly(True)
        self.task.start(lambda report, cancelled: transfer_paths(paths, directory, move=move,
                       report=report, cancelled=cancelled), message='Moving files…' if move else 'Copying files…')

    def drop_link(self, source, directory, kind):
        if self.busy or self.browser.stopping:
            return
        from ...filesystem.links.creation import create_link_in_directory
        self._operation_kind = 'link'
        self.destination = Path(directory)
        self.browser.model.setReadOnly(True)
        def work(report, cancelled):
            from ...runtime.operations import check_cancelled
            check_cancelled(cancelled)
            return create_link_in_directory(source, directory, kind)
        self.task.start(work, message='Creating link…')

    def _completed(self, result, error):
        self.browser.model.setReadOnly(False)
        self.task.hide()
        if self._operation_kind == 'link':
            if not self.browser.stopping:
                self.browser.refresh_changed((self.destination,))
                if error:
                    self._error(error)
            self.browser._maybe_idle()
            return
        if self._operation_kind == 'remove':
            self._removal_completed(result, error)
            return
        paths, move = self.transfer_request
        if result is not None and move and self.clipboard_request is not None:
            completed = tuple(source for source, target in result.completed)
            prune_cut_clipboard(completed, expected=self.clipboard_request)
        if not self.browser.stopping:
            affected = tuple(path.parent for path in paths)
            if result is not None:
                affected += tuple(target.parent for source, target in result.completed)
            self.browser.refresh_changed(affected)
            if error:
                self._error(error)
            elif result is not None and result.failures:
                self._error('\n'.join(f'{source.name}: {issue}' for source, issue in result.failures))
        self.browser._maybe_idle()

    def _renamed(self, parent, before, after):
        views = self.browser.views
        target = Path(parent) / after
        selected = views.selected_rows()
        self._rename_selection = None
        if (len(selected) == 1 and self.browser.model.browse_identity(selected[0]) == target):
            try:
                identity = target.lstat()
            except OSError:
                pass
            else:
                if identity.st_ino:
                    self._rename_selection = (target, qt.QPersistentModelIndex(selected[0]),
                                              views.currentWidget(), views.root, identity)
        for name in (before, after):
            path = Path(parent) / name
            self.browser.model.invalidate(path)
            self.browser.views.covers.invalidate(path)
        self.browser.refresh_changed((Path(parent),))

    def _rename_rows_inserted(self, parent, first, last):
        pending = self._rename_selection
        if pending is None:
            return
        target, previous, _, _, _ = pending
        model = self.browser.model
        if previous.isValid() or model.browse_identity(parent) != target.parent:
            return
        if any(model.browse_identity(model.index(row, 0, parent)) == target
               for row in range(first, last + 1)):
            # The filesystem watcher can briefly replace the renamed row.
            # Wait until the active view's proxy has processed the insertion.
            qt.QTimer.singleShot(0, self, lambda: self._restore_rename_selection(pending))

    def _rename_selection_changed(self):
        pending = self._rename_selection
        if pending is None:
            return
        _, previous, view, root, _ = pending
        views = self.browser.views
        rows = views.selected_rows()
        if views.currentWidget() is not view or views.root != root or (rows and rows != [previous]):
            self._rename_selection = None
        elif not rows:
            # Qt can clear the selection before invalidating a removed row.
            # A deselection that leaves the row intact is the user's choice.
            qt.QTimer.singleShot(0, self, lambda: self._discard_deselected_rename(pending))

    def _discard_deselected_rename(self, pending):
        if (self._rename_selection is not pending or not pending[1].isValid()
                or self.browser.views.selected_rows()):
            return
        try:
            pending[0].lstat()
        except FileNotFoundError:
            # The stale model row can outlive both the path and its selection.
            return
        except OSError:
            pass
        self._rename_selection = None

    def _restore_rename_selection(self, pending):
        if self._rename_selection is not pending:
            return
        target, _, view, root, identity = pending
        views = self.browser.views
        self._rename_selection = None
        if (self.browser.stopping or self.browser.index_search.active
                or views.currentWidget() is not view or views.root != root or views.selected_rows()):
            return
        try:
            if not samestat(identity, target.lstat()):
                return
        except OSError:
            return
        index = self.browser.model.browse_index(target)
        if index.isValid():
            views.select_source(index)

    def _error(self, message):
        qt.QMessageBox.warning(self.browser, 'File operation could not be completed', message)

    def stop(self):
        self.task.request_cancel()
        return self.busy

    def wait(self):
        if self.task.operation is not None:
            self.task.operation.wait()
