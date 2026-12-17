"""Standalone Markdown window menus, title and lifetime management."""

# ----------------------------------------------------------------------------------------------------------------------
# AUTHORSHIP INFORMATION - THIS FILE BELONGS TO MARC-ANDRE VOYER HELPER FUNCTIONS CODEBASE

__author__ = 'Marc-André Voyer'
__copyright__ = 'Copyright (C) 2020-2026, Marc-André Voyer'
__license__ = "MIT License"
__maintainer__ = 'Marc-André Voyer'
__email__ = 'marcandre.voyer@gmail.com'
__status__ = 'Production'

# ----------------------------------------------------------------------------------------------------------------------

from .. import pyside as qt
from .viewer import MarkdownViewer


class MarkdownWindow(qt.QMainWindow):
    document_editor_name = 'Markdown Editor'
    document_editor_id = 'markdown'
    def __init__(self, path=None, parent=None, *, allow_edit=False, storage=None, directory=None):
        super().__init__(parent)
        if directory is not None:
            # Guide windows carry their own navigation and stay outside document workspaces.
            self.document_destination = None
        self.setAttribute(qt.Qt.WidgetAttribute.WA_DeleteOnClose)
        allow_edit = bool(allow_edit or qt.QApplication.keyboardModifiers() & qt.Qt.KeyboardModifier.AltModifier)
        self.viewer = MarkdownViewer(parent=self, allow_edit=allow_edit, storage=storage, directory=directory)
        self.viewer.document_window = self
        self.workspace_controls = self.viewer.workspace_controls
        self.setCentralWidget(self.viewer)
        if self.viewer.allow_edit:
            # Editors in their own window save with an icon at the right end of
            # the top toolbar (embedded hosts such as a notes library save themselves).
            from ..readers.reader_chrome import reader_button
            self.save_button = reader_button(self.viewer, 'Save', action=self.viewer.save_action, icon='save')
            self.viewer.toolbar.addWidget(self.save_button)
        self.viewer.path_changed.connect(lambda path: self._update_title())
        self.viewer.modified_changed.connect(lambda modified: self._update_title())
        self._file_menu = file_menu = self.menuBar().addMenu('File')
        from ..menu_policy import install_menu_policy
        install_menu_policy()
        for action in (self.viewer.new_action, self.viewer.open_action, self.viewer.save_action, self.viewer.save_as_action):
            file_menu.addAction(action)
        file_menu.addSeparator()
        from ..document_host import close_document
        from .editing import markdown_shortcuts
        file_menu.addAction('Close', lambda: close_document(self)).setShortcuts(markdown_shortcuts('close'))
        self._edit_menu = edit_menu = self.menuBar().addMenu('Edit')
        for action in (self.viewer.undo_action, self.viewer.redo_action, self.viewer.cut_action,
                       self.viewer.copy_action, self.viewer.paste_action, self.viewer.select_all_action,
                       self.viewer.find_action):
            edit_menu.addAction(action)
        self._view_menu = view_menu = self.menuBar().addMenu('View')
        if self.viewer.allow_edit:
            view_menu.addAction('Edit / Read', self.viewer.edit_button.click)
        view_menu.addAction('Table of contents', self.viewer.show_contents)
        view_menu.addAction(self.viewer.speech.action)
        view_menu.addAction(self.viewer.fullscreen_action)
        view_menu.addAction('Render Mermaid diagrams', self.viewer.render_diagrams)
        view_menu.addSeparator()
        for action in (self.viewer.text_larger_action, self.viewer.text_smaller_action, self.viewer.text_reset_action):
            view_menu.addAction(action)
        self.setWindowTitle('Documentation')
        self.resize(900, 700)
        if path is None and self.viewer.current_path is None:
            self.viewer.new_document()
        elif path is not None:
            self.viewer.open_document(path)
        self._update_title()

    def _update_title(self):
        path = self.viewer.current_path
        title = path.name if path else 'Markdown'
        self.setWindowTitle(f'{title}{" *" if self.viewer.is_modified else ""} — Markdown')

    def close_revision(self):
        return self.viewer.editor.document().revision(), self.viewer.formatted_editor.document().revision()

    def preflight_close(self):
        from ..document_host import CloseOutcome
        from ..resources.lifecycle import operations_for
        if operations_for(self).busy:
            return CloseOutcome.PENDING
        return CloseOutcome.ACCEPTED if self.viewer.can_close() else CloseOutcome.VETOED

    def closeEvent(self, event):
        from ..document_host import close_is_approved
        from ..resources.picker import resource_tasks_pending
        if resource_tasks_pending(self):
            event.ignore()
            return
        if close_is_approved(self) or self.viewer.can_close():
            self.viewer.speech.stop()
            if self.viewer._diagram_renderer:
                self.viewer._diagram_renderer.cancel()
            super().closeEvent(event)
        else:
            event.ignore()


_windows = set()


def open_markdown(path=None, *, parent=None, allow_edit=False, detached=False, allow_new_tabs=True, directory=None):
    """Open Markdown, or a standalone guide when a directory is provided. Alt enables editing."""
    window = MarkdownWindow(path, parent, allow_edit=allow_edit, directory=directory)
    _windows.add(window)
    window.destroyed.connect(lambda: _windows.discard(window))
    from ..document_host import show_document
    show_document(window, detached=detached, allow_new_tabs=allow_new_tabs)
    return window
