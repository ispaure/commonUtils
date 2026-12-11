"""Rich/source synchronization with explicit editors, document state and callbacks."""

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
from ...formats.markdown import split_frontmatter
from .headings import _iter_headings
from .syntax import HEADING
from .callout_editing import blocking_lines, editable_callouts, has_callouts, restore_callouts
from .session import MarkdownDocumentState
from collections.abc import Callable

_BLOCKER_MARK = qt.QTextFormat.Property.UserProperty + 79


class FormattedEditing:
    """Own rich import/synchronization; no access to the containing viewer."""
    def __init__(self, source: qt.QPlainTextEdit, editor: qt.QTextEdit, mode: qt.QComboBox,
                 document: MarkdownDocumentState, *, set_mode: Callable[[str], None],
                 status: Callable[[str], None], modified: Callable[[bool], None]):
        self.source = source
        self.editor = editor
        self.mode = mode
        self.document = document
        self.set_mode = set_mode
        self.status = status
        self.modified = modified
        self.forcing = False
        self.guidance = None

    def active_editor(self):
        """Choose the rich or source editor from the mode selector."""
        return self.editor if self.mode.currentData() == 'formatted' else self.source

    def pending(self):
        return self.document.rich_snapshot is not None and self.editor.document().toMarkdown() != self.document.rich_snapshot

    def load(self):
        source = self.source.toPlainText()
        self.editor.document().setBaseUrl(
            qt.QUrl.fromLocalFile(str(self.document.loaded_path.parent) + '/') if self.document.loaded_path else qt.QUrl())
        parts = split_frontmatter(source)
        reason = self.unavailable_reason(source)
        if reason:
            self._fall_back(reason)
            return
        body = editable_callouts(parts.body) if has_callouts(parts.body) else parts.body
        if self.document.rich_source is not None and self.document.rich_snapshot is not None and parts.body == split_frontmatter(self.document.rich_source).body:
            self.document.rich_source = source
            return
        self.document.rich_snapshot = None
        self.editor.setMarkdown(body)
        self.editor.document().setModified(False)
        self.document.rich_source = source
        self.document.rich_snapshot = self.editor.document().toMarkdown()

    @staticmethod
    def unavailable_reason(source):
        """Explain why this Markdown must stay in Source mode, or return ''."""
        return FormattedEditing.blocker(source)[0]

    @staticmethod
    def blocker(source):
        """Return (reason, (first, last) source lines) or ('', None)."""
        parts = split_frontmatter(source)
        if not parts.complete:
            return 'Unclosed YAML properties: repair the closing --- in Source mode.', (0, 0)
        # Qt's writer splits quotes and escapes [!type] markers; simple
        # callouts are carried through import/export by callout_editing.
        lines = blocking_lines(parts.body) if has_callouts(parts.body) else None
        if lines is None:
            return '', None
        offset = parts.prefix.count('\n')
        return ('The lines marked in red (nested callouts, or a list, table or code inside a callout) '
                'can only be edited in Source mode without losing their Markdown.',
                (lines[0] + offset, lines[1] + offset))

    def refresh_available(self):
        """Re-enable Formatted once the source no longer needs exact editing."""
        reason, lines = self.blocker(self.source.toPlainText())
        self.set_formatted_available(not reason, reason)
        self.mark_blocker(lines)

    def mark_blocker(self, lines):
        """Tint the source lines that keep Formatted unavailable."""
        marks = [entry for entry in self.source.extraSelections() if not entry.format.property(_BLOCKER_MARK)]
        if lines is not None:
            document = self.source.document()
            for number in range(lines[0], lines[1] + 1):
                block = document.findBlockByNumber(number)
                if not block.isValid():
                    break
                selection = qt.QTextEdit.ExtraSelection()
                selection.cursor = qt.QTextCursor(block)
                color = qt.QColor(220, 40, 40)
                color.setAlpha(60)
                selection.format.setBackground(color)
                selection.format.setProperty(qt.QTextFormat.Property.FullWidthSelection, True)
                selection.format.setProperty(_BLOCKER_MARK, True)
                marks.append(selection)
        self.source.setExtraSelections(marks)

    def _fall_back(self, message):
        # A document-specific fallback; the reader's chosen mode is restored
        # by the host when a document that supports formatted editing opens.
        self.forcing = True
        try:
            self.set_mode('source')
        finally:
            self.forcing = False
        self.refresh_available()
        self.status(message)

    def set_formatted_available(self, available, reason=''):
        """Disable the Formatted choice, explaining why, for this document only."""
        item = self.mode.model().item(self.mode.findData('formatted'))
        if item is None:
            return
        if self.guidance is None:
            self.guidance = self.mode.toolTip()
        item.setEnabled(available)
        item.setToolTip('' if available else reason)
        self.mode.setToolTip(self.guidance if available else f'Formatted is unavailable here. {reason}')

    def sync(self):
        if not self.pending():
            return
        snapshot = self.editor.document().toMarkdown()
        body = restore_callouts(snapshot)
        source = split_frontmatter(self.source.toPlainText()).prefix + body
        self.replace_source(source)
        self.document.rich_source = self.source.toPlainText()
        self.document.rich_snapshot = snapshot
        self.modified(True)

    def replace_source(self, text):
        """Replace source as one undo step without resetting the editor's history."""
        cursor = self.source.textCursor()
        cursor.beginEditBlock()
        cursor.select(qt.QTextCursor.SelectionType.Document)
        cursor.insertText(text)
        cursor.endEditBlock()
        self.source.document().setModified(True)

    def text(self):
        """Return current Markdown, synchronizing actual formatted edits only."""
        self.sync()
        return self.source.toPlainText()

    def scroll_heading(self, anchor):
        for _, _, candidate, block in _iter_headings(self.editor.document(), strip_syntax=True):
            if candidate == anchor:
                self.editor.setTextCursor(qt.QTextCursor(block))
                self.editor.ensureCursorVisible()
                self.editor.setFocus()
                return

    def format_inline(self, marker):
        self.editor.apply_inline_format(marker)
        self.editor.setFocus()

    def format_blocks(self, prefix):
        cursor = self.editor.textCursor()
        cursor.beginEditBlock()
        if prefix == '- ':
            fmt = qt.QTextListFormat()
            fmt.setStyle(qt.QTextListFormat.Style.ListDisc)
            cursor.createList(fmt)
        else:
            start, end = cursor.selectionStart(), cursor.selectionEnd()
            cursor.setPosition(start)
            while True:
                block = cursor.block()
                fmt = block.blockFormat()
                if prefix.startswith('#') or not prefix:
                    level = len(prefix.strip())
                    heading = HEADING.match(block.text())
                    prefix_cursor = qt.QTextCursor(block)
                    if heading:
                        prefix_cursor.movePosition(qt.QTextCursor.MoveOperation.NextCharacter,
                                                   qt.QTextCursor.MoveMode.KeepAnchor, heading.end())
                    prefix_cursor.insertText('#' * level + ' ' if level else '', qt.QTextCharFormat())
                    fmt.setHeadingLevel(level)
                    cursor.setBlockFormat(fmt)
                    chars = qt.QTextCharFormat()
                    chars.setFontWeight(qt.QFont.Weight.Bold if level else qt.QFont.Weight.Normal)
                    size = self.editor.font().pointSizeF()
                    chars.setFontPointSize((size if size > 0 else 12) * ((1.9, 1.6, 1.35, 1.2, 1.1, 1)[level - 1] if level else 1))
                    cursor.select(qt.QTextCursor.SelectionType.BlockUnderCursor)
                    cursor.mergeCharFormat(chars)
                else:
                    fmt.setProperty(qt.QTextFormat.Property.BlockQuoteLevel, 1)
                    cursor.setBlockFormat(fmt)
                following = block.next()
                if not following.isValid() or following.position() >= end:
                    break
                cursor.setPosition(following.position())
        cursor.endEditBlock()
        self.editor.setFocus()

    def format_link(self, url):
        cursor = self.editor.textCursor()
        label = cursor.selectedText().replace('\u2029', ' ') if cursor.hasSelection() else 'link text'
        cursor.beginEditBlock()
        cursor.insertText(f'[{label}](<{url}>)', qt.QTextCharFormat())
        cursor.endEditBlock()
        self.editor.setTextCursor(cursor)
        self.editor.setFocus()
