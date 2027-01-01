"""Bounded thumbnail cache and physical-pixel resolution requirements."""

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
import math
from ...runtime.browsing import BrowseRole
from .. import pyside as qt
from .model import ByteSortModel


class CoverModel(ByteSortModel):
    cover_requested = qt.Signal(object)
    first_uncached_tile = qt.Signal()

    def __init__(self, source, parent=None, *, request_from_data=True):
        super().__init__(source, parent)
        self.sort(0, qt.Qt.SortOrder.AscendingOrder)
        self.icons = OrderedDict()
        self._cover_pixmaps = {}
        self._presented_icons = {}
        self._cover_presentation = None
        self.requested = set()
        self.revisions = {}
        self.render_size = (120, 165)
        self.device_ratio = 1.0
        self.resolutions = {}
        self.epoch = 0
        self.snapshots = {}
        self.defer_requests = False
        self._waiting_for_first_tile = False
        self.painted_badges = set()
        self.badges = {}
        self.request_from_data = request_from_data
        source.modelReset.connect(self.clear_cache)
        source.dataChanged.connect(self._source_changed)
        if hasattr(source, 'snapshot_changed'):
            source.snapshot_changed.connect(self._snapshot_changed)

    def _source_changed(self, first, last, roles=()):
        """Retire cached and in-flight covers when their source row changes."""
        source = self.sourceModel()
        for identity in tuple(self.requested | self.icons.keys()):
            index = source.browse_index(identity)
            if (index.isValid() and index.parent() == first.parent()
                    and first.row() <= index.row() <= last.row()):
                self.invalidate(identity)

    def clear_cache(self):
        self.epoch += 1
        self.icons.clear()
        self._cover_pixmaps.clear()
        self._presented_icons.clear()
        self.requested.clear()
        self.resolutions.clear()
        self.snapshots.clear()
        self.painted_badges.clear()
        self.badges.clear()

    def _snapshot_changed(self):
        self.epoch += 1
        self.requested.intersection_update(self.icons)
        for identity in list(self.icons):
            index = self.sourceModel().browse_index(identity)
            revision = index.data(BrowseRole.Revision) if index.isValid() else None
            if revision is None or revision != self.snapshots.get(identity):
                self.invalidate(identity)

    data_roles = frozenset({qt.Qt.ItemDataRole.DecorationRole})

    def defer_uncached_covers(self):
        self.defer_requests = self._waiting_for_first_tile = True
        self.painted_badges.clear()
        self.badges.clear()

    def visible_badge(self, index):
        source = self.mapToSource(index)
        if source.data(BrowseRole.Container):
            return ''
        identity = source.data(BrowseRole.Identity)
        self.painted_badges.add(identity)
        return self.badges.get(identity, '')

    def request_cover(self, index):
        source = self.mapToSource(index)
        path = source.data(BrowseRole.Identity)
        if path in self.icons or path in self.requested:
            return
        if self.defer_requests:
            if self._waiting_for_first_tile and not source.data(BrowseRole.Container):
                self._waiting_for_first_tile = False
                self.first_uncached_tile.emit()
        elif source.data(BrowseRole.Thumbnail):
            self.requested.add(path)
            self.cover_requested.emit(path)

    def data(self, index, role=qt.Qt.ItemDataRole.DisplayRole):
        if role == qt.Qt.ItemDataRole.DecorationRole and index.column() == 0:
            source = self.mapToSource(index)
            path = source.data(BrowseRole.Identity)
            if path in self.icons:
                self.icons.move_to_end(path)
                if path in self._cover_pixmaps and self._cover_presentation is not None:
                    if path not in self._presented_icons:
                        result = self._cover_presentation(self._cover_pixmaps[path])
                        self._presented_icons[path] = (self.icons[path] if result.isNull() else qt.QIcon(result))
                    return self._presented_icons[path]
                return self.icons[path]
            if self.request_from_data:
                self.request_cover(index)
        value = super().data(index, role)
        if role == qt.Qt.ItemDataRole.DecorationRole and index.column() == 0 and (value is None or value.isNull()):
            source = self.mapToSource(index)
            kind = qt.QStyle.StandardPixmap.SP_DirIcon if source.data(BrowseRole.Container) else qt.QStyle.StandardPixmap.SP_FileIcon
            return qt.QApplication.style().standardIcon(kind)
        return value

    def set_cover_presentation(self, transform):
        """Set or refresh a GUI-thread pixmap transform for decoded cover art."""
        self._cover_presentation = transform
        self._presented_icons.clear()
        for path in tuple(self._cover_pixmaps):
            index = self.mapFromSource(self.sourceModel().browse_index(path))
            if index.isValid():
                self.dataChanged.emit(index, index, [qt.Qt.ItemDataRole.DecorationRole])

    def complete(self, path, data, ratio=1.0, resolution=None):
        path = self.sourceModel().browse_key(path)
        source = self.sourceModel().browse_index(path)
        from ..pyside.raster import raster_pixmap
        pixmap = raster_pixmap(data)
        pixmap.setDevicePixelRatio(ratio)
        self._presented_icons.pop(path, None)
        if pixmap.isNull():
            self._cover_pixmaps.pop(path, None)
        else:
            self._cover_pixmaps[path] = pixmap
        self.resolutions[path] = resolution or self.render_size
        self.snapshots[path] = source.data(BrowseRole.Revision)
        icon = qt.QIcon(pixmap) if not pixmap.isNull() else self.sourceModel().data(source, qt.Qt.ItemDataRole.DecorationRole)
        if icon is None or icon.isNull():
            icon = qt.QApplication.style().standardIcon(qt.QStyle.StandardPixmap.SP_FileIcon)
        self.icons[path] = icon
        self.icons.move_to_end(path)
        while len(self.icons) > 128:
            evicted, _ = self.icons.popitem(last=False)
            self.requested.discard(evicted)
            self.resolutions.pop(evicted, None)
            self.snapshots.pop(evicted, None)
            self._cover_pixmaps.pop(evicted, None)
            self._presented_icons.pop(evicted, None)
        index = self.mapFromSource(source)
        if index.isValid():
            self.dataChanged.emit(index, index, [qt.Qt.ItemDataRole.DecorationRole])

    def invalidate(self, path):
        path = self.sourceModel().browse_key(path)
        self.revisions[path] = self.revisions.get(path, 0) + 1
        self.icons.pop(path, None)
        self._cover_pixmaps.pop(path, None)
        self._presented_icons.pop(path, None)
        self.resolutions.pop(path, None)
        self.snapshots.pop(path, None)
        self.requested.discard(path)
        index = self.mapFromSource(self.sourceModel().browse_index(path))
        if index.isValid():
            self.dataChanged.emit(index, index, [qt.Qt.ItemDataRole.DecorationRole])

    def set_resolution(self, logical_size, ratio):
        size = (math.ceil(logical_size.width() * ratio), math.ceil(logical_size.height() * ratio))
        changed = size != self.render_size or ratio != self.device_ratio
        self.render_size = size
        self.device_ratio = ratio
        if changed:
            for path in list(self.requested):
                previous = self.resolutions.get(path, (0, 0))
                if previous[0] < size[0] or previous[1] < size[1]:
                    self.invalidate(path)
        return changed


def image_thumbnail(data, size):
    """Resize bounded image bytes on a worker, without QPixmap or disk I/O."""
    if not isinstance(size, qt.QSize):
        size = qt.QSize(*size)
    from ..pyside.raster import raster_image
    image = raster_image(data, target=(size.width(), size.height()), pixel_limit=16 * 1024 * 1024)
    if image.isNull():
        return b''
    image = image.scaled(size, qt.Qt.AspectRatioMode.KeepAspectRatio, qt.Qt.TransformationMode.SmoothTransformation)
    output = qt.QBuffer()
    output.open(qt.QIODevice.OpenModeFlag.WriteOnly)
    image.save(output, 'PNG')
    return bytes(output.data())


def local_image_thumbnail(path, size, cancelled=lambda: False):
    """Read/decode one bounded local image on a worker; failures keep file icons.

    Recheck location at execution time, since a queued item may have moved or a
    symlink may now target a network mount. Never create a persistent image cache.
    """
    from pathlib import Path
    from stat import S_ISREG
    from ...filesystem.image_previews import local_image, MAX_IMAGE_BYTES
    from ...filesystem.local_access import check_local_path
    from ...runtime.operations import check_cancelled
    check_cancelled(cancelled)
    if not local_image(path):
        return b''
    try:
        check_local_path(path)
        info = Path(path).stat()
        if not S_ISREG(info.st_mode) or info.st_size > MAX_IMAGE_BYTES:
            return b''
        with Path(path).open('rb') as stream:
            data = stream.read(MAX_IMAGE_BYTES + 1)
        check_cancelled(cancelled)
        if len(data) > MAX_IMAGE_BYTES:
            return b''
        thumbnail = image_thumbnail(data, size)
        check_cancelled(cancelled)
        return thumbnail
    except (OSError, ValueError):
        return b''
