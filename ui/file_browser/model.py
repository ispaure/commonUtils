"""Qt filesystem watching with File/Directory objects as the public data model."""

# ----------------------------------------------------------------------------------------------------------------------
# AUTHORSHIP INFORMATION - THIS FILE BELONGS TO MARC-ANDRE VOYER HELPER FUNCTIONS CODEBASE

__author__ = 'Marc-André Voyer'
__copyright__ = 'Copyright (C) 2020-2026, Marc-André Voyer'
__license__ = "MIT License"
__maintainer__ = 'Marc-André Voyer'
__email__ = 'marcandre.voyer@gmail.com'
__status__ = 'Production'

# ----------------------------------------------------------------------------------------------------------------------

from collections import OrderedDict
from functools import lru_cache
from pathlib import Path
import stat
import sys
from .. import pyside as qt
from ..entry_views import value_less
from ...filesystem.directories import Directory
from ...filesystem.objects import FilesystemObject
from ...filesystem.traversal import natural_path_key
from ...formats.registry import file_types, object_from_path
from ...filesystem import format_size, format_datetime
from ...filesystem.transfers import validate_name
from ...runtime.browsing import BrowseRole
from .index_watcher import create_macos_watcher


def hidden_path(path, *, info=None):
    """Recognize dot names and native hidden metadata for a local entry."""
    path = Path(path)
    if path.name.startswith('.'):
        return True
    info = info if info is not None else qt.QFileInfo(str(path))
    if info.isHidden():
        return True
    if sys.platform == 'darwin':
        try:
            return bool(path.lstat().st_flags & stat.UF_HIDDEN)
        except OSError:
            pass
    return False


def hidden_brush():
    return qt.QApplication.palette().brush(qt.QPalette.ColorRole.PlaceholderText)


@lru_cache(maxsize=64)
def _custom_roles(cls, base):
    """Roles whose values come from Python ``data()`` overrides below ``base``.

    A subclass that overrides ``data`` declares ``data_roles``; one that does
    not keeps every role on its Python ``data()`` (``None``).
    """
    roles = set(base.data_roles)
    for klass in cls.__mro__:
        if klass is base:
            break
        if 'data' in vars(klass):
            if 'data_roles' not in vars(klass):
                return None
            roles |= set(klass.data_roles)
    return frozenset(roles)


def _fill_roles(model, index, roles, custom, native):
    """Fill a multiData span, using Python ``data()`` only where it differs."""
    for position in range(roles.size()):
        role = roles[position]
        value = role.role()
        role.setData(model.data(index, value) if custom is None or value in custom else native(index, value))


@lru_cache(maxsize=4)
def _basic_icons(palette_key):
    provider = qt.QFileIconProvider()
    return provider.icon(provider.IconType.Folder), provider.icon(provider.IconType.File)


class BasicFileIcons(qt.QFileIconProvider):
    """Reuse generic icons without querying desktop shell handlers per path."""

    def __init__(self):
        super().__init__()
        self._folder, self._file = _basic_icons(qt.QApplication.palette().cacheKey())

    def icon(self, value):
        if isinstance(value, qt.QFileInfo):
            return self._folder if value.isDir() else self._file
        if value == self.IconType.Folder:
            return self._folder
        if value == self.IconType.File:
            return self._file
        return super().icon(value)

    def type(self, info):
        if info.isDir():
            return 'Folder'
        suffix = info.suffix()
        return f'{suffix.upper()} file' if suffix else 'File'


def use_basic_file_icons(model):
    """Opt a filesystem model into cached icons for ordinary files and folders."""
    provider = BasicFileIcons()
    model.setIconProvider(provider)
    model._basic_file_icons = provider
    model.setOption(qt.QFileSystemModel.Option.DontUseCustomDirectoryIcons)
    return provider


class BrowserFileSystemModel(qt.QFileSystemModel):
    # Roles answered by data() below; every other role uses Qt's native value.
    data_roles = frozenset({qt.Qt.ItemDataRole.ForegroundRole, qt.Qt.ItemDataRole.DisplayRole,
                            qt.Qt.ItemDataRole.ToolTipRole, *BrowseRole})

    def multiData(self, index, roles):
        # Qt 6.12 delegates request roles in batches. Native implementations
        # bypass Python data() overrides, including our names and folder sizes.
        # A paint asks each cell for several roles; only the overridden ones
        # need the Python data() path.
        custom = _custom_roles(type(self), BrowserFileSystemModel)
        native = lambda item, role: qt.QFileSystemModel.data(self, item, role)
        _fill_roles(self, index, roles, custom, native)

    edit_failed = qt.Signal(str)
    def __init__(self, parent=None):
        super().__init__(parent)
        self.directory_boundary = None
        # Qt can ask for the same nonempty parent thousands of times during an
        # insert. Reuse only its immutable path and call the current policy.
        self._boundary_path = lru_cache(maxsize=1024)(Path)
        self.folder_totals = {}
        self.network_location = False
        self.size_parents = set()
        self._items = OrderedDict()
        self._item_checks = {}
        self._item_check_timer = qt.QTimer(self)
        self._item_check_timer.setSingleShot(True)
        self._item_check_timer.timeout.connect(self._item_checks.clear)
        # Per-path filesystem answers reused within one GUI turn. A paint asks
        # every cell of a row for its roles; stat each path once, not per cell.
        self._turn_values = {}
        self._item_check_timer.timeout.connect(self._turn_values.clear)
        self._root_watcher = create_macos_watcher(self)
        if self._root_watcher is not None:
            self._root_refresh = qt.QTimer(self)
            self._root_refresh.setSingleShot(True)
            self._root_refresh.setInterval(80)
            self._root_refresh.timeout.connect(self._reload_watched_root)
            self._root_watcher.directoryChanged.connect(self._root_changed)
            self.rootPathChanged.connect(self._watch_root)

    def _watch_root(self, root):
        self._root_refresh.stop()
        existing = self._root_watcher.directories()
        if existing:
            self._root_watcher.removePaths(existing)
        if (root and not self.testOption(self.Option.DontWatchForChanges)
                and not self.browse_network(root)):
            self._root_watcher.addPaths([root])

    def _root_changed(self, root):
        if root == self.rootPath() and not self.testOption(self.Option.DontWatchForChanges):
            self._root_refresh.start()

    def _reload_watched_root(self):
        root = self.rootPath()
        if not root or self.testOption(self.Option.DontWatchForChanges) or not Path(root).is_dir():
            return
        # QFileSystemModel marks the old root stale when switching paths,
        # while keeping its model indexes. Revisit it so Qt lists the actual
        # rows after a vnode notification, even if FSEvents is delayed.
        with qt.QSignalBlocker(self):
            self.setRootPath('')
            self.setRootPath(root)

    def _managed_directory(self, index):
        if not index.isValid() or not getattr(self, 'directory_boundary', None):
            return False
        # Views probe rowCount/canFetchMore for every visible row while
        # painting; one boundary answer per path and event turn is enough.
        path = self.filePath(index)
        return self._this_turn(('managed', path), lambda: bool(self.directory_boundary(self._boundary_path(path))))

    def rowCount(self, parent=qt.QModelIndex()):
        rows = super().rowCount(parent)
        # Qt probes leaves repeatedly while updating views after inserts. A
        # node with no loaded rows cannot expose children through rowCount.
        return 0 if rows and self._managed_directory(parent) else rows

    def canFetchMore(self, parent):
        return super().canFetchMore(parent) and not self._managed_directory(parent)

    def fetchMore(self, parent):
        if not self._managed_directory(parent):
            super().fetchMore(parent)

    def item(self, index):
        # Sort/paint can request thousands of roles within one GUI event. Check
        # each path once per turn, retaining stat precision and immediate direct
        # path lookups instead of relying on QFileSystemModel's stale fileInfo.
        path = Path(self.filePath(index))
        cached = self._items.get(path)
        if cached is not None and self._item_checks.get(path) == file_types.revision:
            self._items.move_to_end(path)
            return cached[1]
        result = self.object_for_path(path)
        self._item_checks[path] = file_types.revision
        if not self._item_check_timer.isActive():
            self._item_check_timer.start(0)
        return result

    def _this_turn(self, key, compute):
        try:
            return self._turn_values[key]
        except KeyError:
            value = self._turn_values[key] = compute()
            if not self._item_check_timer.isActive():
                self._item_check_timer.start(0)
            return value

    def object_for_path(self, path):
        path = Path(path)
        try:
            stat = path.stat()
            fingerprint = (stat.st_mtime_ns, stat.st_size, file_types.revision)
        except OSError:
            fingerprint = (None, None, file_types.revision)
        return self._cached_object(path, fingerprint)

    def _cached_object(self, path, fingerprint):
        cached = self._items.get(path)
        if cached is None or cached[0] != fingerprint:
            cached = (fingerprint, object_from_path(path))
            self._items[path] = cached
        self._items.move_to_end(path)
        while len(self._items) > 512:
            self._items.popitem(last=False)
        return cached[1]

    def browse_identity(self, index):
        return Path(self.filePath(index)) if index.isValid() else None

    def browse_key(self, identity):
        return Path(identity)

    def browse_index(self, identity):
        return self.index(str(identity)) if identity is not None else qt.QModelIndex()

    def browse_parent(self, identity):
        return Path(identity).parent

    def browse_within(self, identity, scope):
        return identity == scope or scope in Path(identity).parents

    def browse_network(self, identity):
        from ...filesystem.network import is_network_location
        return is_network_location(identity)

    def prepare_directory(self, identity):
        # Qt can start gathering files as soon as the root path or view index changes.
        option = self.Option.DontWatchForChanges
        network = self.browse_network(identity)
        if self.testOption(option) != network:
            self.setOption(option, network)
        return network

    def browse_root_index(self, identity):
        self.prepare_directory(identity)
        hidden_root = getattr(self, '_browse_hidden_root', None)
        if hidden_root is not None and not self.browse_within(identity, hidden_root):
            self.setFilter(self._browse_hidden_filter)
            self._browse_hidden_root = None
        index = self.browse_index(identity)
        if not index.isValid():
            if getattr(self, '_browse_hidden_root', None) is None:
                self._browse_hidden_filter = self.filter()
                self._browse_hidden_root = identity
            self.setFilter(self._browse_hidden_filter | qt.QDir.Filter.Hidden)
            index = self.setRootPath(str(identity))
        return index

    def refresh_index(self, index):
        path, column = self.filePath(index), index.column()
        refreshed = self._this_turn(('index', path, column),
                                    lambda: qt.QPersistentModelIndex(self.index(path, column)))
        return qt.QModelIndex(refreshed)

    def data(self, index, role=qt.Qt.ItemDataRole.DisplayRole):
        if index.isValid() and role == qt.Qt.ItemDataRole.ForegroundRole:
            path = self.filePath(index)
            if self._this_turn(('hidden', path), lambda: hidden_path(path, info=self.fileInfo(index))):
                return hidden_brush()
        if index.isValid() and role in BrowseRole._value2member_map_:
            if role == BrowseRole.Identity:
                return self.browse_identity(index)
            if role == BrowseRole.Container:
                return self.isDir(index)
            if role == BrowseRole.SortValue:
                if index.column() == 1:
                    if self.isDir(index):
                        stats = self.folder_totals.get(Path(self.filePath(index)))
                        return stats.size if stats is not None and not self.fileInfo(index).isSymLink() else None
                    return self.size(index)
                if index.column() == 3:
                    return self.lastModified(index)
                return self.fileName(index)
            item = self.item(index)
            if role == BrowseRole.Badge:
                if type(item).browser_thumbnail_badge is not FilesystemObject.browser_thumbnail_badge:
                    return item.browser_thumbnail_badge
                return None
            if role == BrowseRole.Thumbnail:
                if item.browser_has_thumbnail:
                    return lambda size, cancelled: item.browser_thumbnail(size)
                from ...filesystem.image_previews import local_image
                if not isinstance(item, Directory) and local_image(item.path):
                    from .thumbnails import local_image_thumbnail
                    return lambda size, cancelled: local_image_thumbnail(item.path, size, cancelled)
                return None
            if role == BrowseRole.Suffix:
                return '' if isinstance(item, Directory) else item.path.suffix
            if role == BrowseRole.Revision:
                return None
        if index.isValid() and role == qt.Qt.ItemDataRole.DisplayRole:
            if index.column() == 0:
                return self.fileName(index)
            if index.column() == 1:
                info = self.fileInfo(index)
                if self.isDir(index):
                    if self.network_location: return '—'
                    stats = self.folder_totals.get(self.browse_identity(index))
                    if info.isSymLink():
                        return '—'
                    return (('≥ ' if not stats.complete else '') + format_size(stats.size)) if stats is not None else '…'
                return format_size(self.size(index)) if info.exists() else '—'
            if index.column() == 3:
                modified = self.lastModified(index)
                if modified.isValid():
                    return format_datetime(modified.toPython())
        if index.isValid() and index.column() == 1 and role == qt.Qt.ItemDataRole.ToolTipRole:
            if self.isDir(index):
                if self.network_location: return 'Folder sizes disabled for network drives'
                stats = self.folder_totals.get(Path(self.filePath(index)))
                state = ('Incomplete / calculating' if not stats.complete else 'Cached; checking for changes'
                         if stats.stale else 'Up to date') if stats is not None else 'Calculating'
                return f'{state}. Recursive logical file size; symbolic links are excluded.'
        return super().data(index, role)

    def setData(self, index, value, role=qt.Qt.ItemDataRole.EditRole):
        if role != qt.Qt.ItemDataRole.EditRole or index.column() != 0:
            return super().setData(index, value, role)
        try:
            if self.isReadOnly():
                return False
            validate_name(value)
            source = Path(self.filePath(index))
            target = source.with_name(value)
            from ...filesystem.local_access import check_local_path
            check_local_path(source, recursive=True)
            check_local_path(target, recursive=True)
            if source == target:
                return True
            # Directory entries distinguish a real collision from a case-only rename
            # on a case-insensitive volume. Qt's rename also refuses racing collisions.
            if (target.exists() or target.is_symlink()) and value in {entry.name for entry in source.parent.iterdir()}:
                raise FileExistsError(f'A file or folder named "{value}" already exists.')
            if not super().setData(index, value, role):
                raise OSError('Could not rename this item. Check its name and write permissions.')
            return True
        except Exception as error:
            self.edit_failed.emit(str(error))
            return False

    def set_folder_totals(self, totals):
        before, totals = self.folder_totals, totals or {}
        if before == totals:
            return
        self.folder_totals = totals
        # Updating every indexed path would make QFileSystemModel load distant
        # folders on the GUI thread. File rows never use a folder total.
        parents = {Path(path) for path in self.size_parents or {self.rootPath()}}
        changed = {}
        for path in before.keys() | totals.keys():
            if path.parent in parents and before.get(path) != totals.get(path):
                index = self.index(str(path), 1)
                if index.isValid():
                    changed.setdefault(path.parent, []).append(index)
        for indexes in changed.values():
            self.dataChanged.emit(min(indexes, key=qt.QModelIndex.row), max(indexes, key=qt.QModelIndex.row),
                                  [qt.Qt.ItemDataRole.DisplayRole, qt.Qt.ItemDataRole.ToolTipRole, BrowseRole.SortValue])

    def invalidate(self, path):
        self._items.pop(Path(path), None)


class ByteSortModel(qt.QSortFilterProxyModel):
    # Subclasses that override data() list the roles it answers, such as
    # CoverModel's thumbnails. Other roles come straight from the source.
    data_roles = frozenset()

    def multiData(self, index, roles):
        # Preserve data() overrides in subclasses such as CoverModel as well.
        custom = _custom_roles(type(self), ByteSortModel)
        source = self.mapToSource(index) if index.isValid() else qt.QModelIndex()
        if custom is None or not source.isValid():
            _fill_roles(self, index, roles, None, None)
            return
        # Let the source fill the whole span in one batch, then replace only
        # the roles this proxy answers itself.
        self.sourceModel().multiData(source, roles)
        if custom:
            for position in range(roles.size()):
                role = roles[position]
                if role.role() in custom:
                    role.setData(self.data(index, role.role()))

    """The list sorts displayed byte totals without changing other view models."""
    def __init__(self, filesystem, parent=None):
        super().__init__(parent)
        self.filesystem = filesystem
        self._native_name = getattr(filesystem, 'fileName', None)
        self._sort_values = OrderedDict()
        self._sort_revision = file_types.revision
        # Invalidate before the proxy's native source-signal handlers can sort.
        filesystem.dataChanged.connect(self._sort_data_changed)
        for signal in (filesystem.modelAboutToBeReset, filesystem.modelReset,
                       filesystem.rowsAboutToBeRemoved, filesystem.rowsRemoved,
                       filesystem.layoutChanged):
            signal.connect(self._clear_sort_values)
        self.setSourceModel(filesystem)
        self.setDynamicSortFilter(True)

    def _clear_sort_values(self, *args):
        self._sort_values.clear()

    def _sort_data_changed(self, first, last, *args):
        if not first.isValid() or not last.isValid():
            self._clear_sort_values()
            return
        parent = first.parent()
        columns = self.filesystem.columnCount(parent)
        if (last.row() - first.row() + 1) * columns >= len(self._sort_values):
            self._clear_sort_values()
            return
        for row in range(first.row(), last.row() + 1):
            for column in range(columns):
                index = self.filesystem.index(row, column, parent)
                self._sort_values.pop(qt.QPersistentModelIndex(index), None)

    def _sort_data(self, index):
        if self._sort_revision != file_types.revision:
            self._clear_sort_values()
            self._sort_revision = file_types.revision
        key = qt.QPersistentModelIndex(index)
        cached = self._sort_values.get(key)
        if cached is None:
            column = index.column()
            name = (self._native_name(index) if self._native_name is not None
                    else str(index.siblingAtColumn(0).data()))
            cached = (index.data(BrowseRole.Container) if column == 0 else None,
                      index.data(BrowseRole.SortValue) if column != 0 else None,
                      natural_path_key(name))
            self._sort_values[key] = cached
            while len(self._sort_values) > 4096:
                self._sort_values.popitem(last=False)
        else:
            self._sort_values.move_to_end(key)
        return cached

    def mapFromSource(self, index):
        if index.isValid() and index.model() is self.filesystem:
            # Disk watching can reorder rows while indexes retain file pointers.
            refresh = getattr(self.filesystem, 'refresh_index', None)
            if refresh:
                index = refresh(index)
        return super().mapFromSource(index)

    def _bytes(self, index):
        return self.filesystem.data(index, BrowseRole.SortValue)

    def lessThan(self, left, right):
        left_values, right_values = self._sort_data(left), self._sort_data(right)
        if left.column() == 0:
            a, b = left_values[0], right_values[0]
            if a != b:
                return bool(a)
        if left.column() != 0:
            a, b = left_values[1], right_values[1]
            decision = value_less(a, b, descending=self.sortOrder() == qt.Qt.SortOrder.DescendingOrder)
            if decision is not None:
                return decision
        return left_values[2] < right_values[2]


class _BrowserSelection(qt.QItemSelectionModel):
    """Accept filesystem indexes from existing browser integrations."""
    def setCurrentIndex(self, index, command):
        if index.model() is self.model().sourceModel():
            index = self.model().mapFromSource(index)
        super().setCurrentIndex(index, command)

    def select(self, selection, command):
        if isinstance(selection, qt.QModelIndex) and selection.model() is self.model().sourceModel():
            selection = self.model().mapFromSource(selection)
        elif isinstance(selection, qt.QItemSelection) and selection and selection[0].model() is self.model().sourceModel():
            selection = self.model().mapSelectionFromSource(selection)
        super().select(selection, command)


class BrowserTree(qt.QTreeView):
    def source_to_view(self, index):
        return self.model().mapFromSource(index) if index.model() is self.model().sourceModel() else index

    def setRootIndex(self, index):
        super().setRootIndex(self.source_to_view(index))

    def rootIndex(self):
        return self.model().mapToSource(super().rootIndex())

    def expand(self, index):
        super().expand(self.source_to_view(index))

    def collapse(self, index):
        super().collapse(self.source_to_view(index))

    def setCurrentIndex(self, index):
        super().setCurrentIndex(self.source_to_view(index))

    def scrollTo(self, index, hint=qt.QAbstractItemView.ScrollHint.EnsureVisible):
        super().scrollTo(self.source_to_view(index), hint)

    def visualRect(self, index):
        return super().visualRect(self.source_to_view(index))

    def edit(self, index, *args):
        return super().edit(self.source_to_view(index), *args)
