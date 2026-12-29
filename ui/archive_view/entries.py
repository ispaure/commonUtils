"""Indexed archive navigation and on-demand table presentation."""

from dataclasses import dataclass

from ...archives.models import Entry
from .. import pyside as qt
from .widgets import size_text


@dataclass(frozen=True, slots=True)
class ArchiveRow:
    path: str
    name: str
    directory: bool
    entry: Entry | None = None

    @property
    def sizes(self):
        return (self.entry.size, self.entry.packed) if not self.directory else (None, None)

    @property
    def modified(self):
        return self.entry.modified if self.entry is not None else ''

    @property
    def protection(self):
        return 'Encrypted' if self.entry is not None and self.entry.encrypted else ''

    @property
    def saved(self):
        size, packed = self.sizes
        return 1 - packed / size if size and packed is not None else None


def archive_rows(members):
    """Index each entry under its parent while retaining original archive paths."""
    folders = {'': {}}
    searchable = {}

    def folder_row(path, entry=None):
        parent, sep, name = path[:-1].rpartition('/')
        folder = parent + sep
        children = folders.setdefault(folder, {})
        if path not in folders:
            folders[path] = {}
        if path not in children or entry is not None:
            children[path] = ArchiveRow(path, name, True, entry)
        return folder

    for entry in members:
        path = entry.name.rstrip('/')
        parent, sep, name = path.rpartition('/')
        folder = parent + sep
        if entry.directory:
            path += '/'
            folder_row(path, entry)
        else:
            folders.setdefault(folder, {})[path] = ArchiveRow(path, name, False, entry)
        while folder:
            ancestor, divider, _ = folder[:-1].rpartition('/')
            if folder in folders.get(ancestor + divider, {}):
                break
            folder = folder_row(folder)
        searchable.setdefault(path, ArchiveRow(path, path.rstrip('/'), entry.directory, entry))
    return folders, tuple(searchable.values())


class ArchiveEntryModel(qt.QAbstractTableModel):
    headers = ('Name', 'Size', 'Packed', 'Saved', 'Modified', 'Protection')

    def __init__(self, parent):
        super().__init__(parent)
        self.rows = []
        style = parent.style()
        self.icons = {True: style.standardIcon(qt.QStyle.StandardPixmap.SP_DirIcon),
                      False: style.standardIcon(qt.QStyle.StandardPixmap.SP_FileIcon)}

    def rowCount(self, parent=qt.QModelIndex()):
        return 0 if parent.isValid() else len(self.rows)

    def columnCount(self, parent=qt.QModelIndex()):
        return 0 if parent.isValid() else len(self.headers)

    def headerData(self, section, orientation, role=qt.Qt.ItemDataRole.DisplayRole):
        if role == qt.Qt.ItemDataRole.DisplayRole and orientation == qt.Qt.Orientation.Horizontal:
            return self.headers[section]

    def data(self, index, role=qt.Qt.ItemDataRole.DisplayRole):
        if not index.isValid():
            return None
        row = self.rows[index.row()]
        column = index.column()
        if role == qt.Qt.ItemDataRole.DecorationRole and column == 0:
            return self.icons[row.directory]
        if role == qt.Qt.ItemDataRole.ToolTipRole:
            return row.path
        if role != qt.Qt.ItemDataRole.DisplayRole:
            return None
        if column == 0:
            return row.name
        if column == 4:
            return row.modified
        if column == 5:
            return row.protection
        if column in (1, 2):
            return size_text(row.sizes[column - 1])
        saved = row.saved
        return f'{saved:.0%}' if saved is not None else '—'

    def set_rows(self, rows):
        self.beginResetModel()
        self.rows = sorted(rows, key=lambda row: (not row.directory, row.name.casefold()))
        self.endResetModel()

    def sort(self, column, order=qt.Qt.SortOrder.AscendingOrder):
        if not self.rows or not 0 <= column < len(self.headers):
            return

        key = (lambda row: row.name.casefold(), lambda row: row.sizes[0] or 0,
               lambda row: row.sizes[1] or 0, lambda row: row.saved or 0,
               lambda row: row.modified.casefold(), lambda row: row.protection.casefold())[column]
        rows = sorted(self.rows, key=lambda row: (not row.directory, key(row)),
                      reverse=order == qt.Qt.SortOrder.DescendingOrder)
        if rows == self.rows:
            return
        self.layoutAboutToBeChanged.emit()
        persistent = self.persistentIndexList()
        if persistent:
            positions = {row.path: i for i, row in enumerate(rows)}
            updated = [self.index(positions[self.rows[index.row()].path], index.column()) for index in persistent]
            self.changePersistentIndexList(persistent, updated)
        self.rows = rows
        self.layoutChanged.emit()
