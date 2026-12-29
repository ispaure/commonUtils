"""Reusable archive contents view; navigation and presentation only.

The owner supplies validated entries and decoded previews and handles requests
for extraction, removal and preview. This widget has no password policy, worker,
filesystem mutations, executable discovery or Logistics imports.
"""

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
from ..entry_views import configure_entry_selection, configure_file_tree
from .entries import ArchiveEntryModel, archive_rows
from .widgets import ImagePreview, size_text


class ArchiveContents(qt.QWidget):
    preview_requested = qt.Signal(str)
    extract_requested = qt.Signal(object)
    remove_requested = qt.Signal(object)
    selection_changed = qt.Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.path = None
        self.members = ()
        self.folder = ''
        self.busy = False
        self.editable = False
        self._folders, self._search_rows = archive_rows(())
        layout = qt.QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.splitter = qt.QSplitter()
        self.folders = qt.QTreeWidget()
        self.folders.setUniformRowHeights(True)
        self.folders.setHeaderLabel('Folders')
        self.folders.setMinimumWidth(140)
        self.folders.setAccessibleName('Archive folders')
        self.folders.itemSelectionChanged.connect(self._folder_selected)
        self.splitter.addWidget(self.folders)
        contents = qt.QWidget()
        content_layout = qt.QVBoxLayout(contents)
        content_layout.setContentsMargins(0, 0, 0, 0)
        row = qt.QHBoxLayout()
        self.up = qt.QToolButton()
        self.up.setIcon(self.style().standardIcon(qt.QStyle.StandardPixmap.SP_ArrowUp))
        self.up.setToolTip('Parent folder (Alt+Up)')
        self.up.setAccessibleName('Parent folder')
        self.up.clicked.connect(self.up_folder)
        row.addWidget(self.up)
        self.breadcrumb = qt.QLabel('Archive contents')
        self.breadcrumb.setTextFormat(qt.Qt.TextFormat.PlainText)
        row.addWidget(self.breadcrumb, 1)
        self.search = qt.QLineEdit()
        self.search.setPlaceholderText('Search all entries…')
        self.search.setClearButtonEnabled(True)
        self.search.setMinimumWidth(180)
        self.search.setAccessibleName('Search archive entries')
        self._search_timer = qt.connect_search(self.search, self._render)
        row.addWidget(self.search)
        content_layout.addLayout(row)
        self.files = qt.QTreeView()
        self._file_model = ArchiveEntryModel(self.files)
        self.files.setModel(self._file_model)
        self.files.setRootIsDecorated(False)
        self.files.setAlternatingRowColors(True)
        configure_entry_selection(self.files)
        configure_file_tree(self.files)
        self.files.setSelectionBehavior(qt.QAbstractItemView.SelectionBehavior.SelectRows)
        self.files.setSortingEnabled(True)
        self.files.setAccessibleName('Archive entries')
        self.files.header().setSectionResizeMode(0, qt.QHeaderView.ResizeMode.Stretch)
        self.files.header().setSectionResizeMode(4, qt.QHeaderView.ResizeMode.ResizeToContents)
        self.files.doubleClicked.connect(self._activate)
        self.files.selectionModel().selectionChanged.connect(self._selection)
        self.files.customContextMenuRequested.connect(self._context_menu)
        content_layout.addWidget(self.files, 1)
        self.empty = qt.QLabel('<h1>Your archive workbench</h1>'
                              '<p>Explore, pack, protect and unpack your files.</p><br>'
                              '<p><b>ZIP for sharing · AES for privacy · TAR for Linux</b></p>'
                              '<p>Open an archive above, or drop files here to start a new one.</p>')
        self.empty.setAlignment(qt.Qt.AlignmentFlag.AlignCenter)
        self.empty.setWordWrap(True)
        self.empty.setMargin(24)
        content_layout.addWidget(self.empty, 1)
        self.splitter.addWidget(contents)
        preview_panel = self.preview_panel = qt.QWidget()
        preview_layout = qt.QVBoxLayout(preview_panel)
        preview_layout.setContentsMargins(0, 0, 0, 0)
        self.details = qt.QLabel('ENTRY DETAILS')
        self.details.setTextFormat(qt.Qt.TextFormat.PlainText)
        self.details.setWordWrap(True)
        preview_layout.addWidget(self.details)
        self.preview_button = qt.QPushButton('Preview file')
        self.preview_button.clicked.connect(self._request_preview)
        preview_layout.addWidget(self.preview_button)
        self.preview_text = qt.QPlainTextEdit()
        self.preview_text.setReadOnly(True)
        self.preview_text.setPlaceholderText('Select a file for details. Preview text and images without extracting them.')
        self.preview_text.setAccessibleName('Archive text preview')
        preview_layout.addWidget(self.preview_text, 1)
        self.preview_image = ImagePreview()
        self.preview_image.setAlignment(qt.Qt.AlignmentFlag.AlignCenter)
        self.preview_image.setAccessibleName('Archive image preview')
        self.image_scroll = qt.resizable_scroll_area()
        self.image_scroll.setWidget(self.preview_image)
        self.image_scroll.hide()
        preview_layout.addWidget(self.image_scroll, 1)
        self.splitter.addWidget(preview_panel)
        self.splitter.setSizes([180, 680, 250])
        layout.addWidget(self.splitter, 1)
        self._render()

    def set_entries(self, path, members):
        self.path = path
        self.members = tuple(members)
        self.folder = ''
        self._folders, self._search_rows = archive_rows(self.members)
        self._search_timer.stop()
        with qt.QSignalBlocker(self.search):
            self.search.clear()
        self._build_folders()
        self._render()

    def set_state(self, *, busy=False, editable=False, closing=False):
        self.busy = busy
        self.editable = editable
        self.setEnabled(not busy and not closing)
        self._selection_state()

    def _selection_state(self):
        selection = self.selected_member()
        self.preview_button.setEnabled(not self.busy and selection is not None and not selection[1])

    def _selected_rows(self):
        return [self._file_model.rows[index.row()] for index in self.files.selectionModel().selectedRows()]

    def selected_paths(self):
        return [row.path for row in self._selected_rows()]

    def selected_member(self):
        """Return the archive path and directory flag for a single selected row."""
        rows = self._selected_rows()
        return (rows[0].path, rows[0].directory) if len(rows) == 1 else None

    def _request_preview(self):
        selection = self.selected_member()
        if selection is not None and not selection[1]:
            self.preview_requested.emit(selection[0])

    def show_preview(self, result):
        if isinstance(result, bytes):
            from ..pyside.raster import raster_pixmap
            pixmap = raster_pixmap(result)
            if pixmap.isNull():
                self.show_preview('The image could not be displayed.')
                return
            self.preview_image.set_preview(pixmap)
            self.preview_text.hide()
            self.image_scroll.show()
        else:
            self.preview_text.setPlainText(result)
            self.preview_text.show()
            self.image_scroll.hide()

    def _build_folders(self):
        self.folders.blockSignals(True)
        self.folders.clear()
        root = qt.QTreeWidgetItem(self.folders, ['All contents'])
        root.setData(0, qt.Qt.ItemDataRole.UserRole, '')
        nodes = {'': root}
        icon = self._file_model.icons[True]
        for folder in sorted(path for path in self._folders if path):
            parent, sep, name = folder[:-1].rpartition('/')
            node = qt.QTreeWidgetItem(nodes[parent + sep], [name])
            node.setData(0, qt.Qt.ItemDataRole.UserRole, folder)
            node.setIcon(0, icon)
            nodes[folder] = node
        root.setExpanded(True)
        self.folders.setCurrentItem(root)
        self._folder_nodes = nodes
        self.folders.blockSignals(False)


    def _folder_selected(self):
        item = self.folders.currentItem()
        if item:
            self.folder = item.data(0, qt.Qt.ItemDataRole.UserRole)
            self._search_timer.stop()
            with qt.QSignalBlocker(self.search):
                self.search.clear()
            self._render()


    def _render(self):
        query = self.search.text().casefold().strip()
        if query:
            rows = (row for row in self._search_rows if query in row.path.casefold())
        else:
            rows = self._folders[self.folder].values()
        with qt.QSignalBlocker(self.files.header()):
            self.files.header().setSortIndicator(0, qt.Qt.SortOrder.AscendingOrder)
        self._file_model.set_rows(rows)
        self.breadcrumb.setText('Search results' if query else '/ ' + self.folder)
        self.empty.setVisible(not self.path)
        self.folders.setVisible(bool(self.path))
        self.preview_panel.setVisible(bool(self.path))
        self.search.setVisible(bool(self.path))
        self.breadcrumb.setVisible(bool(self.path))
        self.up.setVisible(bool(self.path))
        self.files.setVisible(bool(self.path))
        self._selection()


    def context_menu(self):
        if not self.files.selectionModel().hasSelection() or self.busy:
            return None
        menu = qt.QMenu(self)
        if self.preview_button.isEnabled():
            menu.addAction('Preview file', self._request_preview)
        menu.addAction('Extract selected…', lambda: self.extract_requested.emit(self.selected_paths()))
        if self.editable:
            menu.addSeparator()
            menu.addAction('Remove from ZIP…', lambda: self.remove_requested.emit(self.selected_paths()))
        return menu

    def _context_menu(self, position):
        menu = self.context_menu()
        if menu is not None:
            menu.exec(self.files.viewport().mapToGlobal(position))


    def _activate(self, index):
        if not index.isValid():
            return
        row = self._file_model.rows[index.row()]
        if row.directory:
            self.folders.setCurrentItem(self._folder_nodes[row.path])
        else:
            self.preview_requested.emit(row.path)


    def up_folder(self):
        if self.folder and not self.busy:
            self.folders.setCurrentItem(self._folder_nodes[self.folder].parent())


    def _selection(self):
        selection = self._selected_rows()
        self.preview_text.clear()
        self.preview_image.clear()
        self.image_scroll.hide()
        self.preview_text.show()
        if len(selection) == 1:
            row = selection[0]
            entry = row.entry
            details = f'{"FOLDER" if row.directory else "FILE"}\n{row.path}'
            if entry and not row.directory:
                details += f'\n\nSize: {size_text(entry.size)}\nPacked: {size_text(entry.packed)}\nModified: {entry.modified}'
                details += '\nProtection: ' + ('Encrypted' if entry.encrypted else 'None')
            self.details.setText(details)
        else:
            self.details.setText(f'{len(selection)} entries selected' if selection else 'ENTRY DETAILS')
        self._selection_state()
        self.selection_changed.emit()
