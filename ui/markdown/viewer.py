"""Reusable Markdown reading/editing, heading navigation and document history."""

# ----------------------------------------------------------------------------------------------------------------------
# AUTHORSHIP INFORMATION - THIS FILE BELONGS TO MARC-ANDRE VOYER HELPER FUNCTIONS CODEBASE

__author__ = 'Marc-André Voyer'
__copyright__ = 'Copyright (C) 2020-2026, Marc-André Voyer'
__license__ = "MIT License"
__maintainer__ = 'Marc-André Voyer'
__email__ = 'marcandre.voyer@gmail.com'
__status__ = 'Production'

# ----------------------------------------------------------------------------------------------------------------------

from pathlib import Path
from ..outline import OutlineEntry, OutlineList

from .. import pyside as qt
from ..appearance.status_line import StatusLine
from ..readers.reader_chrome import (READER_MARGINS, READER_SPACING, ReaderLabel, ReaderFullscreen, plain_menu_button,
                                     plain_picker, reader_button, show_reader_popup)
from .editing import MarkdownEditingMixin
from .session import MarkdownDocumentState
from .search import SearchHighlights
from .formatted import FormattedEditing
from .properties import MarkdownProperties
from .headings import _iter_headings
from .presentation import MarkdownBrowser, configure_text
from .reading import MarkdownReadingMixin
from .links import render_links
from .tables import TableEditing
from .live_edit import SourceMarkdownEdit, FormattedMarkdownEdit
from .images import AnimatedImages
from .navigation import MarkdownNavigation
from ...formats.markdown import split_frontmatter


class _GuideToolRows(qt.QWidget):
    """Share a line when both tool groups fit in the document column."""
    def __init__(self):
        super().__init__()
        self.setSizePolicy(qt.QSizePolicy.Policy.Ignored, qt.QSizePolicy.Policy.Fixed)
        rows = qt.QBoxLayout(qt.QBoxLayout.Direction.TopToBottom, self)
        rows.setContentsMargins(0, 0, 0, 0)
        rows.setSpacing(0)
        rows.setSizeConstraint(qt.QLayout.SizeConstraint.SetNoConstraint)

    def event(self, event):
        if event.type() in (qt.QEvent.Type.LayoutRequest, qt.QEvent.Type.Resize):
            rows = self.layout()
            if rows is not None and rows.count() == 2:
                required = sum(rows.itemAt(i).widget().sizeHint().width() for i in range(2))
                direction = (qt.QBoxLayout.Direction.LeftToRight if self.width() >= required
                             else qt.QBoxLayout.Direction.TopToBottom)
                if direction != rows.direction():
                    rows.setDirection(direction)
                    self.updateGeometry()
        return super().event(event)


class MarkdownViewer(MarkdownReadingMixin, MarkdownEditingMixin, qt.QWidget):
    """Preview-only by default; allow_edit=True enables optional Markdown editing."""
    path_changed = qt.Signal(object)
    modified_changed = qt.Signal(bool)

    def __init__(self, path=None, parent=None, *, allow_edit=False, storage=None, directory=None):
        super().__init__(parent)
        # Toolbar, properties and page share the reading surface; no inner frames.
        self.setBackgroundRole(qt.QPalette.ColorRole.Base)
        self.setAutoFillBackground(True)
        self.allow_edit = bool(allow_edit)
        self.storage = storage
        self.history = []
        self.history_index = -1
        self.document_state = MarkdownDocumentState()
        self.headings = []
        self.toc_popup = None
        self._folded_callouts = {}
        self._callouts = {}
        self.preferred_edit_mode = 'formatted'
        layout = qt.QVBoxLayout(self)
        layout.setContentsMargins(*READER_MARGINS)
        layout.setSpacing(READER_SPACING)
        # The wiki's search lines up with history above the document column.
        column = layout
        if directory is not None:
            self.document_column = qt.QWidget()
            column = qt.QVBoxLayout(self.document_column)
            column.setContentsMargins(0, 0, 0, 0)
            column.setSpacing(READER_SPACING)
        toolbar = self._build_navigation_toolbar(column, wiki=directory is not None)
        self._build_document_views(storage)
        if directory is not None:
            from .wiki import WikiPanel
            self.wiki = WikiPanel(self, directory)
            column.addWidget(self.document_panel, 1)
            self.wiki_splitter = qt.QSplitter()
            self.wiki_splitter.addWidget(self.wiki)
            self.wiki_splitter.addWidget(self.document_column)
            self.wiki_splitter.setStretchFactor(1, 1)
            self.wiki_splitter.setSizes([260, 740])
            layout.addWidget(self.wiki_splitter, 1)
            if path is None:
                path = self.wiki.catalog.first_page
        else:
            self.wiki = None
            layout.addWidget(self.document_panel, 1)
        self._build_document_properties(column, toolbar)
        self._build_editor_actions(self.document_layout)
        self._build_reading_controls(toolbar)
        if self.wiki is not None:
            # Keep the search box level with the document toolbar row.
            self.wiki.search.setFixedHeight(max(self.wiki.search.sizeHint().height(), toolbar.sizeHint().height()))
        self.status = StatusLine()
        layout.addWidget(self.status)
        self.page_loading = qt.QProgressBar()
        self.page_loading.setRange(0, 0)
        self.page_loading.setAccessibleName('Loading page')
        self.page_loading.setFixedHeight(8)
        layout.insertWidget(0, self.page_loading)
        self.page_loading.hide()
        self.back_button.clicked.connect(self.back)
        self.forward_button.clicked.connect(self.forward)
        self.back_shortcut = self.navigation.back_shortcut
        self.forward_shortcut = self.navigation.forward_shortcut
        self.search_highlights = SearchHighlights(
            self, (self.browser, self.editor, self.formatted_editor), self.pages,
            self.find_text, self.find_bar, self.find_count,
            library_query=lambda: self.wiki.search.text().strip() if self.wiki is not None else '',
            path_changed=self.path_changed)
        self._update_buttons()
        self._diagram_renderer = None
        self._reading_palette_timer = qt.QTimer(self)
        self._reading_palette_timer.setSingleShot(True)
        self._reading_palette_timer.setInterval(0)
        self._reading_palette_timer.timeout.connect(lambda: self._render_source(self.editor.toPlainText()))
        self.browser.installEventFilter(self)
        from .hover import LinkPreview
        self.link_preview = LinkPreview(self)
        if storage is not None:
            for action in (self.new_action, self.open_action, self.save_as_action):
                action.setEnabled(False)
            self.open_action.setEnabled(callable(getattr(storage, 'open_dialog', None)))
            self.save_as_action.setEnabled(self.allow_edit and callable(getattr(storage, 'save_as', None)))
        if path is not None:
            self.open_document(path)
        if self.allow_edit:
            error = self.status.text()
            self.set_editing(True)
            if error:
                self.status.setText(error)

    def _build_navigation_toolbar(self, layout, *, wiki):
        from ..readers.reader_chrome import document_tool_row
        if wiki:
            rows = _GuideToolRows()
            layout.addWidget(rows)
            layout = rows.layout()
            self.navigation_toolbar = document_tool_row(layout)
            self.navigation_toolbar.setAlignment(qt.Qt.AlignmentFlag.AlignLeft)
            self.navigation_bar = self.navigation_toolbar.parentWidget()
        else:
            self.navigation_bar = qt.QWidget(self)
            self.navigation_toolbar = qt.QHBoxLayout(self.navigation_bar)
            self.navigation_toolbar.setContentsMargins(0, 0, 0, 0)
            self.navigation_toolbar.setSpacing(READER_SPACING)
            layout.addWidget(self.navigation_bar)
        self.workspace_controls = self.navigation_toolbar
        self.navigation = MarkdownNavigation(self)
        self.back_button = self.navigation.back_button
        self.forward_button = self.navigation.forward_button
        self.back_button.setToolTip('Previous document or heading (Alt+Left)')
        self.forward_button.setToolTip('Next document or heading (Alt+Right)')
        self.location = qt.QLabel(self)
        self.location.hide()
        self.location.setTextFormat(qt.Qt.TextFormat.PlainText)
        self.location.setTextInteractionFlags(qt.Qt.TextInteractionFlag.TextSelectableByMouse)
        self.document_title = ReaderLabel('Markdown', self)
        self.document_title.setAlignment(qt.Qt.AlignmentFlag.AlignCenter)
        self.document_title.hide()
        self.navigation_toolbar.addWidget(self.navigation)
        self.navigation_toolbar.addStretch(1)
        toolbar = self.toolbar = document_tool_row(layout)
        if wiki:
            layout.setStretch(1, 1)
        self.edit_button = reader_button(self, 'Edit Markdown', icon='edit')
        self.edit_button.setCheckable(True)
        self.edit_button.setToolTip('Switch between reading and editing Markdown')
        self.edit_button.toggled.connect(self.set_editing)
        self.edit_button.setVisible(self.allow_edit)
        self.edit_button.setEnabled(self.allow_edit)
        toolbar.addWidget(self.edit_button)
        self.edit_mode = qt.QComboBox()
        self.edit_mode.addItem('Formatted', 'formatted')
        self.edit_mode.addItem('Source', 'source')
        self.edit_mode.setAccessibleName('Markdown editing mode')
        guidance = 'Formatted edits normalize Markdown syntax. Source mode retains precise syntax.'
        self.edit_mode.setToolTip(guidance)
        self.edit_mode.setAccessibleDescription(guidance)
        self.edit_mode.currentIndexChanged.connect(self._change_edit_mode)
        plain_picker(self.edit_mode)
        self.edit_mode.hide()
        toolbar.addWidget(self.edit_mode)
        self.toc_button = reader_button(self, 'Contents', icon='book-chapters')
        self.toc_button.setToolTip('Contents (jump to a heading)')
        self.toc_button.clicked.connect(self.show_contents)
        toolbar.addWidget(self.toc_button)
        return toolbar

    def place_navigation(self, navigation):
        """Use the viewer's history row only when the host has no row of its own."""
        local = navigation is self.navigation
        self.navigation_bar.setVisible(local)
        self.navigation.setVisible(local)
        self.navigation.set_shortcuts_enabled(local)

    def _build_document_views(self, storage):
        self.browser = MarkdownBrowser()
        self.browser.animated_images = AnimatedImages(self.browser)
        self.browser.setOpenLinks(False)
        self.browser.setOpenExternalLinks(False)
        self.browser.setAccessibleName('Markdown document')
        self.browser.anchorClicked.connect(self.follow_link)
        self.editor = SourceMarkdownEdit()
        self.editor.setReadOnly(not self.allow_edit)
        self.editor.setAccessibleName('Markdown source')
        self.editor.setFont(qt.QFontDatabase.systemFont(qt.QFontDatabase.SystemFont.FixedFont))
        self.editor.document().modificationChanged.connect(self._modified_changed)
        self.formatted_editor = FormattedMarkdownEdit()
        self.formatted = FormattedEditing(self.editor, self.formatted_editor, self.edit_mode,
                                         self.document_state, set_mode=self.set_edit_mode,
                                         status=lambda text: self.status.setText(text),
                                         modified=self._modified_changed)
        for editor in (self.editor, self.formatted_editor):
            editor.image_base = lambda: self.document_state.loaded_path.parent if self.document_state.loaded_path else None
            editor.local_image_drops = storage is None
        for widget in (self.browser, self.formatted_editor):
            configure_text(widget)
        configure_text(self.editor, source=True)
        self.formatted_editor.linkActivated.connect(self.follow_link)
        self.formatted_editor.setReadOnly(not self.allow_edit)
        if storage is not None:
            self.browser.resource_loader = storage.load_resource
            self.formatted_editor.document().resource_loader = storage.load_resource
        self.formatted_editor.setAccessibleName('Formatted Markdown editor')
        from .videos import InlineVideos
        def video_source(url):
            if storage is not None:
                loader = getattr(storage, 'video_source', None)
                return loader(url) if loader is not None else None
            return url.toString() if url.isLocalFile() and Path(url.toLocalFile()).is_file() else None
        self.browser.inline_videos = InlineVideos(self.browser, video_source)
        self.formatted_editor.inline_videos = InlineVideos(self.formatted_editor, video_source)
        self.formatted_editor.document().contentsChanged.connect(self._formatted_changed)
        self.formatted_editor.undoAvailable.connect(lambda available: self._update_edit_actions())
        self.formatted_editor.redoAvailable.connect(lambda available: self._update_edit_actions())
        self.pages = qt.QStackedWidget()
        self.pages.addWidget(self.browser)
        self.pages.addWidget(self.editor)
        self.pages.addWidget(self.formatted_editor)
        self.document_panel = qt.QWidget()
        self.document_layout = qt.QVBoxLayout(self.document_panel)
        self.document_layout.setContentsMargins(0, 0, 0, 0)
        self.document_layout.setSpacing(READER_SPACING)
        self.document_layout.addWidget(self.pages, 1)

    def _build_document_properties(self, layout, toolbar):
        self.properties = MarkdownProperties(self)
        self.properties.changed.connect(self._apply_properties)
        # Property links use the same resolution as wiki links in the body.
        self.properties.link_activated.connect(self.follow_link)
        self.properties.tag_activated.connect(self.search_tag)
        layout.insertWidget(layout.indexOf(self.document_panel), self.properties)
        self._properties_align_timer = qt.QTimer(self)
        self._properties_align_timer.setSingleShot(True)
        self._properties_align_timer.setInterval(0)
        self._properties_align_timer.timeout.connect(self._align_properties)
        self.pages.currentChanged.connect(lambda index: self._properties_align_timer.start())
        self.properties.layout_changed.connect(self._properties_align_timer.start)
        self.properties.hide()
        self.properties_button = qt.QToolButton(self)
        self.properties_button.setText('…')
        self.properties_button.setAccessibleName('Markdown document options')
        self.properties_button.setToolTip('Document properties')
        self.properties_button.setPopupMode(qt.QToolButton.ToolButtonPopupMode.InstantPopup)
        plain_menu_button(self.properties_button)
        self.properties_menu = qt.QMenu(self.properties_button)
        self.add_property_action = self.properties_menu.addAction('Add property', lambda: self.properties.edit_property())
        self.edit_yaml_action = self.properties_menu.addAction('Edit YAML…', self.properties.edit_yaml)
        self.properties_button.setMenu(self.properties_menu)
        self.properties_button.setVisible(self.allow_edit)
        self.add_property_action.setEnabled(False)
        self.edit_yaml_action.setEnabled(False)
        self.properties.editable_changed.connect(self.add_property_action.setEnabled)
        self.properties.editable_changed.connect(self.edit_yaml_action.setEnabled)
        toolbar.addWidget(self.properties_button)
        self._properties_timer = qt.QTimer(self)
        self._properties_timer.setSingleShot(True)
        self._properties_timer.setInterval(200)
        self._properties_timer.timeout.connect(lambda: self.properties.refresh(self.editor.toPlainText()))
        self._properties_timer.timeout.connect(self.formatted.refresh_available)
        self.editor.textChanged.connect(lambda: self._properties_timer.start())

    def _build_reading_controls(self, toolbar):
        self.diagrams_button = reader_button(self, 'Render Mermaid diagrams', text='Diagrams')
        self.diagrams_button.clicked.connect(self.render_diagrams)
        self.diagrams_button.hide()
        toolbar.addWidget(self.diagrams_button)
        from ..readers.read_aloud import ReadAloud
        from .speech import prepare_document
        self.speech = ReadAloud(self, None, text_widget=self.browser,
                                prepared_provider=lambda: prepare_document(self.browser))
        self.speech.anchor = reader_button(self, 'Read aloud', action=self.speech.action, icon='speaker')
        toolbar.addWidget(self.speech.anchor)
        self.browser.textChanged.connect(self.speech.stop)
        self.edit_button.toggled.connect(self.speech.stop)
        self._build_reading_appearance(toolbar)
        self.fullscreen_action = self._action('Full screen', lambda: self.fullscreen.toggle(), 'full-screen')
        self.fullscreen_action.setCheckable(True)
        self.fullscreen = ReaderFullscreen(self, self.fullscreen_action)
        toolbar.addWidget(reader_button(self, 'Full screen', action=self.fullscreen_action, icon='fullscreen'))
        self.escape_shortcut = qt.QShortcut(qt.QKeySequence('Escape'), self)
        self.escape_shortcut.setContext(qt.Qt.ShortcutContext.WidgetWithChildrenShortcut)
        self.escape_shortcut.activated.connect(self._escape)

    def set_edit_mode(self, mode):
        """Choose 'formatted' (default) or 'source', preserving unsaved edits."""
        index = self.edit_mode.findData(mode)
        if index < 0:
            raise ValueError('Editing mode must be formatted or source')
        self.edit_mode.setCurrentIndex(index)

    def _change_edit_mode(self, index):
        if not self.formatted.forcing:
            self.preferred_edit_mode = self.edit_mode.currentData()
        self._sync_formatted()
        if self.edit_button.isChecked():
            self.set_editing(True)

    def _restore_preferred_edit_mode(self):
        """Undo a previous document's Source fallback without moving focus."""
        if self.edit_mode.currentData() == self.preferred_edit_mode:
            return
        if self.preferred_edit_mode == 'formatted' and self.formatted.unavailable_reason(self.editor.toPlainText()):
            return
        blocked = self.edit_mode.blockSignals(True)
        self.edit_mode.setCurrentIndex(self.edit_mode.findData(self.preferred_edit_mode))
        self.edit_mode.blockSignals(blocked)
        if self.edit_button.isChecked():
            self.pages.setCurrentWidget(self.active_editor())
            self.properties.set_editable(self.edit_mode.currentData() == 'formatted')
            self._update_edit_actions()

    def _update_edit_actions(self):
        if not hasattr(self, 'undo_action'):
            return
        self._update_table_actions()
        enabled = self.edit_button.isChecked()
        document = self.active_editor().document()
        self.undo_action.setEnabled(enabled and document.isUndoAvailable())
        self.redo_action.setEnabled(enabled and document.isRedoAvailable())
        for action in (self.cut_action, self.paste_action, self.bold_action, self.italic_action,
                       self.code_action, self.link_action):
            action.setEnabled(enabled)

    def active_editor(self):
        return self.formatted.active_editor()

    def _rich_pending(self):
        return self.formatted.pending()

    def _load_formatted(self):
        return self.formatted.load()

    def _sync_formatted(self):
        return self.formatted.sync()

    def _replace_source_text(self, text):
        return self.formatted.replace_source(text)

    def markdown_text(self):
        return self.formatted.text()

    def _scroll_formatted_heading(self, anchor):
        return self.formatted.scroll_heading(anchor)

    def format_inline(self, marker):
        return self.formatted.format_inline(marker)

    def format_blocks(self, prefix):
        return self.formatted.format_blocks(prefix)

    def format_link(self, url):
        return self.formatted.format_link(url)

    def _formatted_changed(self):
        # Keep the widget's overridable dirty-state contract at the UI boundary.
        if self.document_state.rich_snapshot is not None:
            self._modified_changed(self.is_modified)

    def _refresh_search_highlights(self):
        return self.search_highlights.refresh()

    def _reveal_library_match(self):
        return self.search_highlights.reveal_library_match()

    def _select_search_match(self, target, cursor, scope):
        return self.search_highlights.select(target, cursor, scope)

    def _clear_search_selection(self, scope):
        return self.search_highlights.clear_selection(scope)

    def _build_table_actions(self):
        self.tables = TableEditing(self, self.formatted_editor, self.format_menu, action=self._action,
                                   enabled=lambda: self.allow_edit and self.edit_button.isChecked()
                                   and self.active_editor() is self.formatted_editor)
        self.table_insert_action = self.tables.insert_action

    def _update_table_actions(self):
        if hasattr(self, 'tables'):
            self.tables.update()

    def _insert_table_dialog(self):
        return self.tables.insert_dialog()

    def _edit_table(self, operation):
        return self.tables.edit(operation)

    def show_contents(self):
        if self.toc_popup is not None and self.toc_popup.isVisible():
            self.toc_popup.hide()
            return
        self._render_source(self.markdown_text())
        if self.toc_popup is not None:
            self.toc_popup.close()
            self.toc_popup.deleteLater()
        self.toc_popup = qt.QFrame(self, qt.Qt.WindowType.Popup)
        self.toc_popup.setFrameShape(qt.QFrame.Shape.StyledPanel)
        self.toc_popup.setAccessibleName('Markdown table of contents')
        layout = qt.QVBoxLayout(self.toc_popup)
        layout.addWidget(qt.QLabel('Table of contents'))
        listing = OutlineList()
        listing.setAccessibleName('Document headings')
        listing.set_entries(OutlineEntry(anchor, title, anchor, level - 1)
                            for level, title, anchor in self.headings)
        if not self.headings:
            layout.addWidget(qt.QLabel('This document has no headings.'))
        layout.addWidget(listing)
        listing.itemClicked.connect(self._select_heading)
        listing.itemActivated.connect(self._select_heading)
        self.toc_popup.resize(min(380, self.width()), min(420, max(140, self.height())))
        show_reader_popup(self.toc_popup, self.toc_button, align_right=True)
        listing.setFocus()

    def _select_heading(self, item):
        anchor = item.data(qt.Qt.ItemDataRole.UserRole)
        self.toc_popup.close()
        # Heading navigation never reloads the file or discards unsaved source.
        if self.edit_button.isChecked() and self.active_editor() is self.formatted_editor:
            self._scroll_formatted_heading(anchor)
            return
        if self.edit_button.isChecked():
            self.set_editing(False)
        if self.current_path is not None:
            url = qt.QUrl()
            url.setFragment(anchor)
            self.follow_link(url)
        else:
            self.browser.scrollToAnchor(anchor)
        self.browser.setFocus()

    @property
    def current_path(self):
        return Path(self.history[self.history_index]['url'].toLocalFile()) if self.history_index >= 0 else None

    def _update_buttons(self):
        self.back_button.setEnabled(self.history_index > 0)
        self.forward_button.setEnabled(0 <= self.history_index < len(self.history) - 1)

    def _remember_scroll(self):
        if self.history_index >= 0:
            self.history[self.history_index]['scroll'] = self.browser.verticalScrollBar().value()

    def _render(self, url, scroll=None):
        qt.QApplication.setOverrideCursor(qt.Qt.CursorShape.WaitCursor)
        try:
            self.page_loading.show()
            self.page_loading.repaint()
            return self._render_page(url, scroll)
        finally:
            self.page_loading.hide()
            qt.QApplication.restoreOverrideCursor()

    def _render_page(self, url, scroll=None):
        path = Path(url.toLocalFile())
        try:
            if path.suffix.lower() not in ('.md', '.markdown'):
                raise ValueError('This viewer opens Markdown (.md or .markdown) files.')
            if self.storage is None:
                from ...filesystem.local_access import check_local_path
                check_local_path(path)
            data = self.storage.read_bytes(path) if self.storage is not None else path.read_bytes()
            text = data.decode('utf-8-sig')
        except (OSError, UnicodeError, ValueError) as error:
            self.status.setText(f'Cannot open {path}: {error}')
            return False
        if path != self.document_state.loaded_path:
            self._folded_callouts.clear()
        self.document_state.load(path, data)
        self.document_title.setText(path.name)
        self.editor.setPlainText(text)
        self.editor.document().setModified(False)
        self.formatted.refresh_available()
        self._restore_preferred_edit_mode()
        if self.edit_button.isChecked() and self.edit_mode.currentData() == "formatted":
            self._load_formatted()
        self._render_source(text, preserve_selection=False)
        self.location.setText(str(path))
        self.status.clear()
        if scroll is not None:
            self.browser.verticalScrollBar().setValue(scroll)
        elif url.fragment():
            self.browser.scrollToAnchor(url.fragment())
        else:
            self.browser.verticalScrollBar().setValue(0)
        return True

    def search_tag(self, tag):
        """Search the library for a tag clicked in Properties."""
        if self.wiki is not None:
            self.wiki.search.setText('#' + tag)
            self.wiki.search.setFocus()
        else:
            self.status.setText(f'Tag: #{tag}')

    def _apply_properties(self, updated):
        if not self.allow_edit:
            return
        # Property edits must not replace an unsynchronized, freshly edited body.
        current = self.markdown_text()
        prefix = split_frontmatter(updated).prefix
        body = split_frontmatter(current).body
        text = prefix + body
        if text == current:
            return
        self._replace_source_text(text)
        self._render_source(text)
        if self.edit_button.isChecked() and self.active_editor() is self.formatted_editor:
            self._load_formatted()
        self._modified_changed(True)

    def open_document(self, path, *, fragment=''):
        if not self._confirm_leave():
            return False
        try:
            url = qt.QUrl.fromLocalFile(str(Path(path).expanduser().resolve()))
            url.setFragment(fragment)
        except (OSError, RuntimeError, ValueError) as error:
            self.status.setText(f'Cannot open {path}: {error}')
            return False
        self._remember_scroll()
        if not self._render(url):
            return False
        del self.history[self.history_index + 1:]
        self.history.append({'url': url, 'scroll': self.browser.verticalScrollBar().value()})
        self.history_index = len(self.history) - 1
        self._update_buttons()
        self._update_edit_actions()
        self.path_changed.emit(self.current_path)
        return True

    def follow_link(self, link):
        url = qt.QUrl(link)
        if url.scheme() in ('callout-edit', 'callout-edit-end'):
            return  # Formatted-editing callout markers are not navigation.
        if url.scheme() == 'callout':
            try:
                callout = self._callouts[int(url.path())]
            except (KeyError, ValueError):
                return
            if callout.foldable:
                self._folded_callouts[callout.key] = not callout.collapsed
                self._render_source(self.markdown_text())
            return
        if url.scheme().lower() in ('https', 'http', 'mailto'):
            if not qt.QDesktopServices.openUrl(url):
                self.status.setText('Could not open the link in your default application.')
            return
        if self.current_path is None:
            return
        original = url.toString(qt.QUrl.ComponentFormattingOption.FullyEncoded)
        base = qt.QUrl.fromLocalFile(str(self.current_path))
        url = base.resolved(url)
        if not url.isLocalFile():
            self.status.setText(f'Unsupported link: {url.toString()}')
            return
        if (self.storage is not None and qt.QUrl(original).path()
                and Path(url.toLocalFile()) != self.current_path
                and hasattr(self.storage, 'open_markdown_link')):
            self.storage.open_markdown_link(original)
            return
        if self.storage is None:
            try:
                from ...formats.markdown.wiki import resolve_document_link
                from urllib.parse import urlsplit
                parts = urlsplit(original)
                name = ('//' + parts.netloc if parts.netloc else '') + parts.path
                candidate = resolve_document_link(name, base=self.current_path.parent) if name else self.current_path
                if candidate.suffix.lower() not in ('.md', '.markdown'):
                    from ..text_editor import open_text_file
                    open_text_file(candidate, self.window())
                    return
                fragment = url.fragment()
                url = qt.QUrl.fromLocalFile(str(candidate))
                url.setFragment(fragment)
            except (OSError, ValueError) as error:
                self.status.setText(f'Cannot open link: {error}')
                return
        if Path(url.toLocalFile()) == self.current_path:
            self._remember_scroll()
            self._render_source(self.markdown_text())
            self.browser.scrollToAnchor(url.fragment())
            del self.history[self.history_index + 1:]
            self.history.append({'url': url, 'scroll': self.browser.verticalScrollBar().value()})
            self.history_index = len(self.history) - 1
            self._update_buttons()
            self.path_changed.emit(self.current_path)
        else:
            if self.storage is not None:
                self.storage.open_link(Path(url.toLocalFile()), url.fragment())
            else:
                self.open_document(url.toLocalFile(), fragment=url.fragment())

    def _navigate_history(self, offset):
        index = self.history_index + offset
        if not 0 <= index < len(self.history):
            return
        entry = self.history[index]
        same_document = Path(entry['url'].toLocalFile()) == self.current_path
        if not same_document and not self._confirm_leave():
            return
        self._remember_scroll()
        if same_document:
            self._render_source(self.markdown_text())
            self.browser.verticalScrollBar().setValue(entry['scroll'])
        if same_document or self._render(entry['url'], entry['scroll']):
            self.history_index = index
            self._update_buttons()
            self.path_changed.emit(self.current_path)

    def back(self):
        self._navigate_history(-1)

    def forward(self):
        self._navigate_history(1)

    def _escape(self):
        if self.toc_popup is not None and self.toc_popup.isVisible():
            self.toc_popup.close()
        elif self.appearance_popup is not None and self.appearance_popup.isVisible():
            self.appearance_popup.close()
        elif self.find_bar.isVisible():
            self.close_find()
            (self.active_editor() if self.edit_button.isChecked() else self.browser).setFocus()
        else:
            self.fullscreen.leave()

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() == qt.QEvent.Type.PaletteChange and hasattr(self, '_reading_palette_timer'):
            # Restyle the preview only: palette changes never dirty an editor or
            # replace an undo stack. Rich editing keeps its imported styles;
            # reopening a document adopts the current palette.
            self._reading_palette_timer.start()

    def eventFilter(self, watched, event):
        if watched is self.browser and event.type() == qt.QEvent.Type.PaletteChange:
            # Application palette and stylesheet updates arrive separately.
            # Wait for the child text widget's final palette before importing.
            self._reading_palette_timer.start()
        return super().eventFilter(watched, event)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, '_diagram_renderer'):
            self._fit_diagrams()
        if hasattr(self, '_properties_align_timer'):
            self._properties_align_timer.start()

    def _align_properties(self):
        """Line the Properties panel up with the active page's text column."""
        page = self.pages.currentWidget()
        document = getattr(page, 'document', None)
        if not callable(document) or not self.properties.isVisible():
            return
        frame = document().rootFrame().frameFormat()
        # The root frame margin already includes Qt's document margin.
        inset = page.frameWidth()
        origin = page.viewport().mapTo(self, qt.QPoint(0, 0)).x() - self.properties.mapTo(self, qt.QPoint(0, 0)).x()
        left = max(0, int(origin + inset + frame.leftMargin()))
        right = max(0, int(self.properties.width() - origin - page.viewport().width() + inset + frame.rightMargin()))
        self.properties.set_column_margins(left, right)

    def closeEvent(self, event):
        self.browser.inline_videos.clear()
        self.formatted_editor.inline_videos.clear()
        self.speech.stop()
        if self._diagram_renderer:
            self._diagram_renderer.cancel()
        super().closeEvent(event)
