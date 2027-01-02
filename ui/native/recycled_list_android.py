"""Android bridge; all row construction/binding stays in the Java adapter."""

# ----------------------------------------------------------------------------------------------------------------------
# AUTHORSHIP INFORMATION - THIS FILE BELONGS TO MARC-ANDRE VOYER HELPER FUNCTIONS CODEBASE

__author__ = 'Marc-André Voyer'
__copyright__ = 'Copyright (C) 2020-2026, Marc-André Voyer'
__license__ = "MIT License"
__maintainer__ = 'Marc-André Voyer'
__email__ = 'marcandre.voyer@gmail.com'
__status__ = 'Production'

# ----------------------------------------------------------------------------------------------------------------------

import weakref

from toga_android.widgets.base import Widget
from java import dynamic_proxy
from io.github.ispaure.commonutils import FileListView


class AndroidFileList(Widget):
    def set_enabled(self, enabled):
        self.native.setEnabled(bool(enabled))

    def get_vertical_position(self):
        return self.native.getVerticalPosition()

    def get_max_vertical_position(self):
        return self.native.getMaxVerticalPosition()

    def set_vertical_position(self, value):
        self.native.setVerticalPosition(round(value))

    def create(self):
        self.native = FileListView(self._native_activity)
        appearance = self.interface.appearance
        self.native.setMetrics(appearance.row_height, appearance.body_text, appearance.caption_text, appearance.icon_size)
        self.native.setTitleLines(appearance.title_lines)
        owner = weakref.ref(self)

        class Listener(dynamic_proxy(FileListView.Listener)):
            def onActivate(self, index, generation):
                impl = owner()
                if impl is not None and generation == impl.generation:
                    impl.interface.on_select()

            def onVisible(self, index, generation):
                impl = owner()
                if impl is not None and generation == impl.generation:
                    impl.interface.row_visible(index)

            def onContext(self, index, generation):
                impl = owner()
                if impl is not None and generation == impl.generation:
                    impl.interface.on_primary_action(row=impl.interface.data[index],
                        anchor=lambda: impl.native.getRowActionView(index, generation))

        class TreeListener(dynamic_proxy(FileListView.TreeListener)):
            def onToggle(self, index, generation):
                current = owner()
                if current is not None:
                    target = current.tree_row(index, generation)
                    if target is not None:
                        target[0].toggle(target[1])

            def onStartDrag(self, index, generation):
                current = owner()
                target = current.tree_row(index, generation) if current is not None else None
                return bool(target is not None and target[0].start_drag(target[1]))

            def onCanDrop(self, index, generation):
                current = owner()
                target = current.tree_row(index, generation) if current is not None else None
                return bool(target is not None and target[0].can_drop(target[1]))

            def onDrop(self, index, generation):
                current = owner()
                target = current.tree_row(index, generation) if current is not None else None
                return bool(target is not None and target[0].drop(target[1]))

            def onEndDrag(self, generation):
                current = owner()
                if current is not None and generation == current.generation:
                    actions = getattr(current.interface, 'tree_actions', None)
                    if actions is not None:
                        actions.end_drag()

        self.tree_listener = TreeListener()
        self.native.setTreeListener(self.tree_listener)
        self.listener = Listener()
        self.native.setListener(self.listener)
        self.generation = 0
        self.refresh_palette()

    def tree_row(self, index, generation):
        if (generation == self.generation and self.interface.enabled and not self.interface.updating
                and 0 <= index < len(self.interface.data)):
            actions = getattr(self.interface, 'tree_actions', None)
            if actions is not None:
                return actions, self.interface.data[index]
        return None

    def refresh_palette(self):
        from android.graphics import Color
        appearance = self.interface.appearance
        colors = appearance.palette(self.native.getResources().getConfiguration().uiMode & 0x30 == 0x20)
        high_contrast = appearance.high_contrast()
        roles = getattr(appearance, 'contrast_selection', None)
        if high_contrast and roles is not None:
            selected_fill, selected_text = (colors[role] for role in roles)
        elif high_contrast:
            selected_fill, selected_text = '#000000', '#ffffff'
        else:
            selected_fill, selected_text = colors['hover'], colors['text']
        self.native.setPalette(*[Color.parseColor(value) for value in
            (colors['text'], colors['muted'], colors['surface'], selected_text, selected_fill,
             colors['accent'], colors['border'])], high_contrast)
        self.colors = colors
        for row in getattr(self.interface, 'data', None) or ():
            if getattr(row, 'accessory_caption', None) is not None:
                self._accessory_caption(row)

    def _accessory_caption(self, row):
        from android.graphics import Color
        caption, role = row.accessory_caption
        self.native.setRowAccessoryCaption(row.index, caption,
            Color.parseColor(self.colors.get(role, self.colors['muted'])), self.generation)

    def change_source(self, source):
        actions = getattr(self.interface, 'tree_actions', None)
        if actions is not None:
            actions.end_drag()
        self.generation += 1
        self.native.setObserveRows(bool(getattr(self.interface, 'observe_rows', False)))
        self.native.setRowKind(getattr(self.interface, 'row_kind', 'File'))
        self.native.setRows([row.title for row in source], [row.subtitle for row in source],
                            [row.folder for row in source], self.generation)
        if actions is not None:
            icon = getattr(self.interface, 'tree_landing_icon', None)
            self.native.setTreeRows([int(getattr(row, 'tree_depth', 0)) for row in source],
                [-1 if getattr(row, 'tree_expanded', None) is None else int(row.tree_expanded) for row in source],
                [bool(getattr(row, 'tree_landing', False)) for row in source],
                icon._impl.native if icon is not None else None, actions.drag_token)
        self.native.setHiddenRows([bool(getattr(row, 'hidden', False)) for row in source])
        folder, item = (self.interface.appearance.icon(kind) for kind in (True, False))
        self.native.setIcons(folder._impl.native if folder is not None else None,
                             item._impl.native if item is not None else None)
        for index, row in enumerate(source):
            if getattr(row, 'thumbnail', False):
                self.native.setRowIcon(index, row.icon._impl.native, self.generation)
            if getattr(row, 'accessory_caption', None) is not None:
                self._accessory_caption(row)

    def source_change(self, *, item):
        if item.index < len(self.interface.data) and self.interface.data[item.index] is item:
            image = item.icon._impl.native if item.thumbnail else None
            self.native.setRowIcon(item.index, image, self.generation)
            if getattr(item, 'accessory_caption', None) is not None:
                self._accessory_caption(item)

    def source_insert(self, **kwargs):
        self.change_source(self.interface.data)

    source_remove = source_insert
    source_clear = source_insert

    def get_selection(self):
        index = self.native.getCheckedItemPosition()
        return index if index >= 0 else None

    def scroll_to_row(self, row):
        self.native.setSelection(row)

    def set_refresh_enabled(self, enabled):
        pass

    def set_primary_action_enabled(self, enabled):
        self.native.setContextActions(bool(enabled))

    def set_secondary_action_enabled(self, enabled):
        pass

    def after_on_refresh(self, widget, result):
        pass
