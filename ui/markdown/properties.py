"""Properties panel for Markdown YAML frontmatter; no library state.

Each property shows a type icon, its name and an inline value editor. Lists and
tags appear as removable pills, wiki links and URLs stay clickable, and the type
icon menu changes a property's type, renames or removes it. Hosts can supply a
:class:`PropertyTypes` registry backed by their own stored type assignments.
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

from html import escape
from ...formats.markdown import split_frontmatter, replace_property, replace_frontmatter
from ...formats.markdown.property_editing import (PROPERTY_TYPES, TYPE_LABELS, LIST_TYPES, YAML_TYPE, PropertyTypes,
                                                  property_rows, parse_input, apply_edit, infer_type, value_segments,
                                                  display_text)
from ..appearance.formatting_icons import FormattingIcon
from ..appearance.icons import set_painted_icon
from .. import pyside as qt


def property_type(value, name=''):
    """Display label of a value's inferred type (compatibility helper)."""
    return TYPE_LABELS[infer_type(name, value)]


def value_text(value):
    if isinstance(value, (list, tuple)):
        return '\n'.join(display_text(item) for item in value)
    return display_text(value)


_LABEL_KINDS = {label: kind for kind, label in PROPERTY_TYPES}


def typed_value(kind, text):
    """Parse dialog-style text for a type label (compatibility helper)."""
    key = _LABEL_KINDS.get(kind, kind)
    if key == 'text':
        return text
    return parse_input(key, text)


def _links_html(text, link_color):
    parts = []
    for label, target in value_segments(text):
        if target is None:
            parts.append(escape(label))
        else:
            parts.append(f'<a href="{escape(target, quote=True)}" style="color:{link_color}">{escape(label)}</a>')
    return ''.join(parts)


class _Flow(qt.QLayout):
    """Left-to-right wrapping layout for value pills."""

    def __init__(self, parent=None, spacing=4):
        super().__init__(parent)
        self._items = []
        self._gap = spacing
        self.setContentsMargins(0, 0, 0, 0)

    def addItem(self, item):
        self._items.append(item)

    def count(self):
        return len(self._items)

    def itemAt(self, index):
        return self._items[index] if 0 <= index < len(self._items) else None

    def takeAt(self, index):
        return self._items.pop(index) if 0 <= index < len(self._items) else None

    def expandingDirections(self):
        return qt.Qt.Orientation(0)

    def hasHeightForWidth(self):
        return True

    def heightForWidth(self, width):
        return self._arrange(qt.QRect(0, 0, width, 0), apply=False)

    def setGeometry(self, rect):
        super().setGeometry(rect)
        self._arrange(rect, apply=True)

    def sizeHint(self):
        return self.minimumSize()

    def minimumSize(self):
        size = qt.QSize()
        for item in self._items:
            size = size.expandedTo(item.minimumSize())
        return size

    def _arrange(self, rect, apply):
        x, y, line = rect.x(), rect.y(), 0
        for item in self._items:
            hint = item.sizeHint()
            if x + hint.width() > rect.right() + 1 and line:
                x, y, line = rect.x(), y + line + self._gap, 0
            if apply:
                item.setGeometry(qt.QRect(qt.QPoint(x, y), hint))
            x += hint.width() + self._gap
            line = max(line, hint.height())
        return y + line - rect.y()


class _LinkLabel(qt.QLabel):
    """Rich text with clickable links; clicking elsewhere requests editing."""
    edit_requested = qt.Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setTextFormat(qt.Qt.TextFormat.RichText)
        self.setTextInteractionFlags(qt.Qt.TextInteractionFlag.LinksAccessibleByMouse
                                     | qt.Qt.TextInteractionFlag.LinksAccessibleByKeyboard)
        self.setOpenExternalLinks(False)
        self.setWordWrap(True)
        self.setMinimumHeight(26)
        self._hovered = ''
        self.linkHovered.connect(lambda link: setattr(self, '_hovered', link))

    def mouseReleaseEvent(self, event):
        super().mouseReleaseEvent(event)
        if event.button() == qt.Qt.MouseButton.LeftButton and not self._hovered:
            self.edit_requested.emit()


class _TextValue(qt.QStackedWidget):
    """Text, number, date and date-time values; links display until clicked."""
    committed = qt.Signal(object)
    link_activated = qt.Signal(str)

    def __init__(self, kind, value, editable, link_color, parent=None):
        super().__init__(parent)
        self.kind, self.editable = kind, editable
        self.original = display_text(value)
        self.display = _LinkLabel()
        self.display.linkActivated.connect(self.link_activated.emit)
        self.display.edit_requested.connect(self.begin_edit)
        self.input = qt.QLineEdit(self.original)
        self.input.setFrame(False)
        self.input.setReadOnly(not editable)
        self.input.setPlaceholderText({'number': 'Empty', 'date': 'YYYY-MM-DD',
                                       'datetime': 'YYYY-MM-DDTHH:MM'}.get(kind, 'Empty'))
        self.input.editingFinished.connect(self._finish)
        self.addWidget(self.display)
        self.addWidget(self.input)
        segments = value_segments(self.original)
        if any(target for _, target in segments):
            self.display.setText(_links_html(self.original, link_color))
            self.setCurrentWidget(self.display)
        else:
            self.setCurrentWidget(self.input)
        if kind in ('date', 'datetime') and editable:
            self.calendar = qt.QToolButton(self.input)
            self.calendar.setAutoRaise(True)
            self.calendar.setCursor(qt.Qt.CursorShape.PointingHandCursor)
            set_painted_icon(self.calendar, FormattingIcon, 'property_date')
            self.calendar.setToolTip('Choose a date')
            self.calendar.setAccessibleName('Choose a date')
            self.calendar.clicked.connect(self._choose_date)
            action = qt.QWidgetAction(self.input)
            action.setDefaultWidget(self.calendar)
            self.input.addAction(action, qt.QLineEdit.ActionPosition.TrailingPosition)

    def focus_widget(self):
        return self.input

    def begin_edit(self):
        if self.editable:
            self.setCurrentWidget(self.input)
            self.input.setFocus()
            self.input.selectAll()

    def _finish(self):
        if self.input.text() != self.original:
            self.original = self.input.text()
            self.committed.emit(self.input.text())
        elif self.display.text() and not self.input.hasFocus():
            self.setCurrentWidget(self.display)

    def _choose_date(self):
        menu = qt.QMenu(self)
        calendar = qt.QCalendarWidget(menu)
        current = qt.QDate.fromString(self.input.text()[:10], 'yyyy-MM-dd')
        if current.isValid():
            calendar.setSelectedDate(current)
        action = qt.QWidgetAction(menu)
        action.setDefaultWidget(calendar)
        menu.addAction(action)
        def chosen(day):
            text = day.toString('yyyy-MM-dd')
            if self.kind == 'datetime':
                time = self.input.text()[10:] or 'T00:00'
                text += time
            self.input.setText(text)
            menu.close()
            self._finish()
        calendar.clicked.connect(chosen)
        menu.exec(self.calendar.mapToGlobal(qt.QPoint(0, self.calendar.height())))


class _Pill(qt.QFrame):
    removed = qt.Signal()
    activated = qt.Signal(str)

    def __init__(self, text, editable, tag, colors, parent=None):
        super().__init__(parent)
        self.setObjectName('propertyPill')
        background, foreground, link = colors
        self.setStyleSheet(f'#propertyPill{{background:{background};border-radius:11px}}'
                           f'#propertyPill QLabel{{color:{foreground}}}'
                           f'#propertyPill QToolButton{{border:0;color:{foreground};padding:0 2px}}')
        layout = qt.QHBoxLayout(self)
        layout.setContentsMargins(9, 1, 4 if editable else 9, 1)
        layout.setSpacing(2)
        self.text = text
        label = qt.QLabel()
        label.setTextFormat(qt.Qt.TextFormat.RichText)
        label.setTextInteractionFlags(qt.Qt.TextInteractionFlag.LinksAccessibleByMouse)
        if tag:
            label.setText(f'<a href="tag:{escape(text, quote=True)}" style="color:{foreground};'
                          f'text-decoration:none">{escape(text)}</a>')
        else:
            label.setText(_links_html(text, link))
        label.linkActivated.connect(self.activated.emit)
        layout.addWidget(label)
        if editable:
            remove = qt.QToolButton()
            remove.setText('×')
            remove.setAccessibleName(f'Remove {text}')
            remove.setToolTip(f'Remove {text}')
            remove.setCursor(qt.Qt.CursorShape.PointingHandCursor)
            remove.clicked.connect(lambda: self.removed.emit())
            layout.addWidget(remove)
        self.setFixedHeight(24)


class _ListValue(qt.QWidget):
    """List, tags and aliases as pills, with an inline entry to append items."""
    committed = qt.Signal(object)
    link_activated = qt.Signal(str)
    tag_activated = qt.Signal(str)

    def __init__(self, kind, items, editable, colors, parent=None):
        super().__init__(parent)
        self.kind, self.items = kind, list(items)
        layout = _Flow(self)
        for index, item in enumerate(self.items):
            pill = _Pill(item, editable, kind == 'tags', colors)
            pill.removed.connect(lambda index=index: self._remove(index))
            pill.activated.connect(self._activated)
            layout.addWidget(pill)
        self.input = qt.QLineEdit()
        self.input.setFrame(False)
        self.input.setPlaceholderText('Empty' if not self.items else '')
        self.input.setAccessibleName('Add item')
        self.input.setMinimumWidth(80)
        self.input.setFixedHeight(24)
        self.input.returnPressed.connect(self._append)
        self.input.editingFinished.connect(self._append)
        self.input.setVisible(editable)
        if editable or not self.items:
            layout.addWidget(self.input)
        if not editable and not self.items:
            self.input.setReadOnly(True)
            self.input.show()

    def focus_widget(self):
        return self.input

    def _activated(self, link):
        if link.startswith('tag:'):
            self.tag_activated.emit(link[4:])
        else:
            self.link_activated.emit(link)

    def _remove(self, index):
        self.committed.emit(self.items[:index] + self.items[index + 1:])

    def _append(self):
        text = self.input.text().strip()
        if text:
            self.input.clear()
            # Pasted comma-separated tags become separate pills.
            additions = [part for part in (text.split(',') if self.kind == 'tags' else [text]) if part.strip()]
            self.committed.emit(self.items + additions)


class _CheckValue(qt.QCheckBox):
    committed = qt.Signal(object)
    link_activated = qt.Signal(str)

    def __init__(self, value, editable, parent=None):
        super().__init__(parent)
        self.setChecked(bool(value))
        self.setEnabled(editable)
        self.setAccessibleName('Checked')
        self.toggled.connect(lambda checked: self.committed.emit(checked))

    def focus_widget(self):
        return self


class _RawValue(qt.QLabel):
    committed = qt.Signal(object)
    link_activated = qt.Signal(str)

    def __init__(self, value, parent=None):
        super().__init__(display_text(value).rstrip(), parent)
        self.setTextFormat(qt.Qt.TextFormat.PlainText)
        font = qt.QFontDatabase.systemFont(qt.QFontDatabase.SystemFont.FixedFont)
        self.setFont(font)
        self.setForegroundRole(qt.QPalette.ColorRole.PlaceholderText)
        self.setToolTip('Complex YAML. Edit it with Edit YAML… or Source mode.')
        self.setWordWrap(True)

    def focus_widget(self):
        return self


class MarkdownProperties(qt.QWidget):
    """Typed property rows above a Markdown document.

    ``changed`` carries the complete updated Markdown; hosts keep their body.
    """
    changed = qt.Signal(str)
    editable_changed = qt.Signal(bool)
    link_activated = qt.Signal(str)
    tag_activated = qt.Signal(str)
    layout_changed = qt.Signal()

    def __init__(self, parent=None, *, types=None):
        super().__init__(parent)
        self.source = ''
        self.data = {}
        self.rows = []
        self.editable = False
        self.types = types if types is not None else PropertyTypes()
        self._signature = None
        self._adding = None
        self._focus_after = None
        layout = qt.QVBoxLayout(self)
        layout.setContentsMargins(4, 4, 4, 8)
        layout.setSpacing(4)
        header = qt.QHBoxLayout()
        header.setSpacing(4)
        self.toggle = qt.QToolButton()
        self.toggle.setAutoRaise(True)
        self.toggle.setText('Properties')
        self.toggle.setToolButtonStyle(qt.Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.toggle.setCheckable(True)
        self.toggle.setChecked(True)
        self.toggle.setStyleSheet('QToolButton{border:0;background:transparent;padding:2px 0}')
        self.toggle.setAccessibleName('Properties')
        self.toggle.setToolTip('Show or hide properties')
        font = self.toggle.font()
        font.setBold(True)
        font.setPointSizeF(font.pointSizeF() * 1.1)
        self.toggle.setFont(font)
        self.toggle.toggled.connect(self._set_expanded)
        set_painted_icon(self.toggle, FormattingIcon, 'chevron_down')
        header.addWidget(self.toggle)
        header.addStretch()
        self.yaml_button = qt.QToolButton()
        self.yaml_button.setAutoRaise(True)
        self.yaml_button.setText('…')
        self.yaml_button.setToolTip('More property options')
        self.yaml_button.setAccessibleName('More property options')
        self.yaml_button.setPopupMode(qt.QToolButton.ToolButtonPopupMode.InstantPopup)
        menu = qt.QMenu(self.yaml_button)
        menu.addAction('Add property', self.begin_add)
        menu.addAction('Edit YAML…', self.edit_yaml)
        self.yaml_button.setMenu(menu)
        header.addWidget(self.yaml_button)
        layout.addLayout(header)
        self.body = qt.QWidget()
        body = qt.QVBoxLayout(self.body)
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(2)
        self.grid_host = qt.QWidget()
        self.grid = qt.QGridLayout(self.grid_host)
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.grid.setHorizontalSpacing(8)
        self.grid.setVerticalSpacing(2)
        self.grid.setColumnMinimumWidth(1, 110)
        self.grid.setColumnStretch(2, 1)
        body.addWidget(self.grid_host)
        self.add_button = qt.QPushButton('+  Add property')
        self.add_button.setFlat(True)
        self.add_button.setCursor(qt.Qt.CursorShape.PointingHandCursor)
        self.add_button.setStyleSheet('QPushButton{text-align:left;padding:4px 6px}')
        self.add_button.setToolTip('Add a property')
        self.add_button.clicked.connect(self.begin_add)
        body.addWidget(self.add_button, 0, qt.Qt.AlignmentFlag.AlignLeft)
        self.error = qt.QLabel()
        self.error.setWordWrap(True)
        self.error.setTextFormat(qt.Qt.TextFormat.PlainText)
        body.addWidget(self.error)
        layout.addWidget(self.body)
        self.setAccessibleName('YAML properties')
        # Follow the document column's width; never widen it or squeeze side panels.
        self.setSizePolicy(qt.QSizePolicy.Policy.Ignored, qt.QSizePolicy.Policy.Maximum)
        self.set_editable(False)

    def set_column_margins(self, left, right):
        """Align rows with the document's text column; hosts pass page insets."""
        layout = self.layout()
        margins = layout.contentsMargins()
        if (margins.left(), margins.right()) != (left, right):
            layout.setContentsMargins(left, margins.top(), right, margins.bottom())

    # -- State -------------------------------------------------------------------------------------------------------

    def set_types(self, types):
        self.types = types if types is not None else PropertyTypes()
        self._signature = None
        self.refresh(self.source)

    def set_editable(self, enabled):
        self.editable = bool(enabled)
        if not self.editable:
            self._adding = None
        self._signature = None
        self.refresh(self.source)
        self.editable_changed.emit(self.editable)

    def _set_expanded(self, expanded):
        self.grid_host.setVisible(expanded)
        self.add_button.setVisible(expanded and self.editable)
        set_painted_icon(self.toggle, FormattingIcon, 'chevron_down' if expanded else 'chevron_right')

    def _colors(self):
        palette = self.palette()
        accent = palette.color(qt.QPalette.ColorRole.Accent if hasattr(qt.QPalette.ColorRole, 'Accent')
                               else qt.QPalette.ColorRole.Highlight)
        link = palette.color(qt.QPalette.ColorRole.Link).name()
        background = qt.QColor(accent)
        background.setAlphaF(0.16)
        tag = (f'rgba({background.red()},{background.green()},{background.blue()},{background.alphaF():.2f})',
               accent.name(), link)
        mid = palette.color(qt.QPalette.ColorRole.Mid)
        mid.setAlphaF(0.35)
        plain = (f'rgba({mid.red()},{mid.green()},{mid.blue()},{mid.alphaF():.2f})',
                 palette.color(qt.QPalette.ColorRole.Text).name(), link)
        return tag, plain, link

    def refresh(self, text):
        self.source = text
        self.error.clear()
        try:
            rows = property_rows(text, self.types)
            self.data = {row.name: row.value for row in rows}
        except ValueError as error:
            rows, self.data = [], {}
            self.error.setText(str(error))
        signature = (self.editable, tuple((row.name, row.kind, repr(row.value)) for row in rows), self._adding)
        if signature != self._signature:
            self._signature = signature
            self._rebuild(rows)
        self.rows = rows
        self.error.setVisible(bool(self.error.text()))
        # A note without properties shows only a quiet "Add property" while
        # editing, and nothing at all while reading.
        empty = not rows and not self.error.text() and self._adding is None
        self.toggle.setVisible(not empty)
        self.yaml_button.setVisible(self.editable and not empty)
        muted = self.palette().color(qt.QPalette.ColorRole.PlaceholderText).name()
        self.add_button.setStyleSheet('QPushButton{text-align:left;padding:4px 6px;border:0;color:%s%s}'
                                      % (muted, ';font-size:11px' if empty else ''))
        self.add_button.setVisible(self.editable and (empty or self.toggle.isChecked()))
        self.setVisible(bool(rows or self.error.text() or self._adding is not None or self.editable))
        self.layout_changed.emit()

    def _clear_grid(self):
        while self.grid.count():
            item = self.grid.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.hide()
                widget.deleteLater()

    def _rebuild(self, rows):
        focused = self._focus_after
        self._focus_after = None
        self._clear_grid()
        tag_colors, plain_colors, link = self._colors()
        self.value_widgets = {}
        for index, row in enumerate(rows):
            icon = qt.QToolButton()
            icon.setAutoRaise(True)
            icon.setCursor(qt.Qt.CursorShape.PointingHandCursor if self.editable else qt.Qt.CursorShape.ArrowCursor)
            set_painted_icon(icon, FormattingIcon, 'property_' + row.kind)
            icon.setToolTip(row.label + (' — click to change type, rename or remove' if self.editable else ''))
            icon.setAccessibleName(f'{row.name} property options ({row.label})')
            icon.clicked.connect(lambda checked=False, name=row.name, button=icon: self._show_property_menu(name, button))
            icon.setEnabled(True)
            name = qt.QLabel(row.name)
            name.setToolTip(row.name)
            name.setContextMenuPolicy(qt.Qt.ContextMenuPolicy.CustomContextMenu)
            name.customContextMenuRequested.connect(
                lambda point, name=row.name, label=name: self._show_property_menu(name, label, point))
            name.setMinimumHeight(26)
            if row.kind in LIST_TYPES:
                value = _ListValue(row.kind, row.items, self.editable,
                                   tag_colors if row.kind == 'tags' else plain_colors)
                value.tag_activated.connect(self.tag_activated.emit)
            elif row.kind == 'checkbox':
                value = _CheckValue(row.value, self.editable)
            elif row.kind == YAML_TYPE:
                value = _RawValue(row.value)
            else:
                value = _TextValue(row.kind, row.value, self.editable, link)
            value.setAccessibleName(f'{row.name} value')
            value.committed.connect(lambda raw, row=row: self._commit(row.name, row.kind, raw))
            value.link_activated.connect(self.link_activated.emit)
            self.value_widgets[row.name] = value
            self.grid.addWidget(icon, index, 0, qt.Qt.AlignmentFlag.AlignTop)
            self.grid.addWidget(name, index, 1, qt.Qt.AlignmentFlag.AlignTop)
            self.grid.addWidget(value, index, 2)
        if self._adding is not None and self.editable:
            self._build_add_row(len(rows))
        elif focused in self.value_widgets:
            target = self.value_widgets[focused].focus_widget()
            qt.QTimer.singleShot(0, target, target.setFocus)

    def _build_add_row(self, index):
        kind = self._adding
        icon = qt.QToolButton()
        icon.setAutoRaise(True)
        set_painted_icon(icon, FormattingIcon, 'property_' + kind)
        icon.setToolTip(f'{TYPE_LABELS[kind]} — click to choose the type')
        icon.setAccessibleName('New property type')
        menu = qt.QMenu(icon)
        for key, label in PROPERTY_TYPES:
            action = menu.addAction(label, lambda key=key: self._set_adding_type(key))
            action.setCheckable(True)
            action.setChecked(key == kind)
        icon.setMenu(menu)
        icon.setPopupMode(qt.QToolButton.ToolButtonPopupMode.InstantPopup)
        self.new_name = qt.QLineEdit(getattr(self, '_adding_name', ''))
        self.new_name.setPlaceholderText('Property name')
        self.new_name.setAccessibleName('New property name')
        known = sorted({*self.types.assigned, *self.data} - set(self.data), key=str.lower)
        completer = qt.QCompleter(known, self.new_name)
        completer.setCaseSensitivity(qt.Qt.CaseSensitivity.CaseInsensitive)
        completer.setFilterMode(qt.Qt.MatchFlag.MatchContains)
        self.new_name.setCompleter(completer)
        self.new_name.returnPressed.connect(self._finish_add)
        cancel = qt.QShortcut(qt.QKeySequence(qt.Qt.Key.Key_Escape), self.new_name)
        cancel.setContext(qt.Qt.ShortcutContext.WidgetShortcut)
        cancel.activated.connect(self.cancel_add)
        hint = qt.QLabel('Press Enter to add, Esc to cancel')
        hint.setForegroundRole(qt.QPalette.ColorRole.PlaceholderText)
        self.grid.addWidget(icon, index, 0)
        self.grid.addWidget(self.new_name, index, 1)
        self.grid.addWidget(hint, index, 2)
        qt.QTimer.singleShot(0, self.new_name, self.new_name.setFocus)

    # -- Editing -----------------------------------------------------------------------------------------------------

    def begin_add(self):
        if not self.editable:
            return
        if not self.toggle.isChecked():
            self.toggle.setChecked(True)
        self._adding_name = ''
        self._adding = 'text'
        self._signature = None
        self.refresh(self.source)

    # Compatibility: hosts call edit_property() to add the first property.
    def edit_property(self, item=None):
        if item is None:
            self.begin_add()
        elif isinstance(item, str) and item in self.value_widgets:
            widget = self.value_widgets[item]
            getattr(widget, 'begin_edit', widget.focus_widget().setFocus)()

    def cancel_add(self):
        self._adding = None
        self._signature = None
        self.refresh(self.source)

    def _set_adding_type(self, kind):
        self._adding_name = self.new_name.text()
        self._adding = kind
        self._signature = None
        self.refresh(self.source)

    def _finish_add(self):
        name = self.new_name.text().strip()
        if not name:
            return self.cancel_add()
        kind = self._adding
        if kind == 'text' and self.types.get(name):
            kind = self.types.get(name)
        def add():
            self._adding = None
            if self.apply_edit({'op': 'add', 'name': name, 'kind': kind}):
                self._focus_after = name
                self._signature = None
                self.refresh(self.source)
                self.edit_property(name)
            else:
                self._adding = kind
                self._adding_name = name
        qt.QTimer.singleShot(0, self, add)

    def _commit(self, name, kind, raw):
        # Defer: the emitting editor is replaced while the document refreshes.
        def commit():
            try:
                value = parse_input(kind, raw)
            except ValueError as error:
                self._show_error(str(error))
                return
            self._focus_after = None
            self.apply_property(name, value)
        qt.QTimer.singleShot(0, self, commit)

    def _show_error(self, message):
        self.error.setText(message)
        self.error.show()
        self.show()

    def apply_property(self, name, value=None, *, remove=False):
        if not self.editable:
            return False
        try:
            updated = replace_property(self.source, name, value, remove=remove)
        except ValueError as error:
            self._show_error(str(error))
            return False
        if updated != self.source:
            self.changed.emit(updated)
        return True

    def apply_edit(self, edit):
        """Apply a structured edit (see ``property_editing.apply_edit``)."""
        if not self.editable:
            return False
        try:
            updated = apply_edit(self.source, edit, self.types)
        except (ValueError, OSError) as error:
            self._show_error(str(error))
            return False
        self._signature = None
        if updated != self.source:
            self.changed.emit(updated)
        else:
            self.refresh(self.source)
        return True

    def change_type(self, name, kind):
        return self.apply_edit({'op': 'type', 'name': name, 'kind': kind})

    def remove_property(self, name):
        return self.apply_property(name, remove=True)

    def rename_property(self, name, new_name=None):
        if not self.editable:
            return False
        if new_name is None:
            new_name, accepted = qt.QInputDialog.getText(self, 'Rename property', 'Property name', text=name)
            if not accepted:
                return False
        return self.apply_edit({'op': 'rename', 'name': name, 'to': new_name})

    def _show_property_menu(self, name, anchor, point=None):
        if not self.editable or name not in self.data:
            return
        current = next((row.kind for row in self.rows if row.name == name), 'text')
        menu = qt.QMenu(anchor)
        types = menu.addMenu('Property type')
        complex_value = current == YAML_TYPE
        types.setEnabled(not complex_value)
        for key, label in PROPERTY_TYPES:
            action = types.addAction(label, lambda key=key: qt.QTimer.singleShot(0, self, lambda: self.change_type(name, key)))
            set_painted_icon(action, FormattingIcon, 'property_' + key)
            action.setCheckable(True)
            action.setChecked(key == current)
        menu.addAction('Rename…', lambda: qt.QTimer.singleShot(0, self, lambda: self.rename_property(name)))
        menu.addSeparator()
        menu.addAction('Remove', lambda: qt.QTimer.singleShot(0, self, lambda: self.remove_property(name)))
        if complex_value:
            menu.addSeparator()
            menu.addAction('Edit YAML…', self.edit_yaml)
        position = anchor.mapToGlobal(point if point is not None else qt.QPoint(0, anchor.height()))
        menu.exec(position)

    def edit_yaml(self):
        if not self.editable:
            return
        dialog = qt.QDialog(self)
        dialog.setWindowTitle('Edit YAML properties')
        layout = qt.QVBoxLayout(dialog)
        source = qt.QPlainTextEdit(split_frontmatter(self.source).yaml_text)
        layout.addWidget(source)
        error = qt.QLabel()
        error.setWordWrap(True)
        error.setTextFormat(qt.Qt.TextFormat.PlainText)
        layout.addWidget(error)
        buttons = qt.QDialogButtonBox(qt.QDialogButtonBox.StandardButton.Ok | qt.QDialogButtonBox.StandardButton.Cancel)
        layout.addWidget(buttons)
        buttons.rejected.connect(dialog.reject)
        def accept():
            try:
                updated = replace_frontmatter(self.source, source.toPlainText())
                if updated != self.source:
                    self.changed.emit(updated)
                dialog.accept()
            except ValueError as problem:
                error.setText(str(problem))
        buttons.accepted.connect(accept)
        dialog.resize(520, 400)
        dialog.exec()
