"""A short list of names edited one per row, for list-valued settings.

Settings stored as lists (INI `list-str`, tester groups, patterns) should not be
typed as comma-separated text: commas can be part of a name, and rows are
easier to add, rename and remove.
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

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QPushButton, QWidget


class ListEditor(QWidget):
    """Edit a short list of names, one per row, instead of comma-separated text.

    Type in the box and press Enter (or Add); double-click a row to rename it;
    Remove deletes the selected row. Duplicates and blank names are ignored.
    `text()` joins with ", " for callers that still store one string.
    """
    changed = Signal()

    def __init__(self, placeholder='Add…', parent=None):
        super().__init__(parent)
        from PySide6.QtWidgets import QHBoxLayout, QLineEdit, QListWidget, QVBoxLayout, QAbstractItemView
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)
        self.list = QListWidget()
        self.list.setEditTriggers(QAbstractItemView.EditTrigger.DoubleClicked
                                  | QAbstractItemView.EditTrigger.EditKeyPressed)
        self.list.setMaximumHeight(self.list.fontMetrics().lineSpacing() * 5 + 12)
        self.list.itemChanged.connect(self._renamed)
        self.list.itemSelectionChanged.connect(self._update)
        row = QHBoxLayout()
        self.entry = QLineEdit()
        self.entry.setPlaceholderText(placeholder)
        self.entry.returnPressed.connect(self.add_entry)
        self.entry.textChanged.connect(self._update)
        self.add_button = QPushButton('Add')
        self.add_button.clicked.connect(self.add_entry)
        self.remove_button = QPushButton('Remove')
        self.remove_button.clicked.connect(self.remove_selected)
        for widget in (self.entry, self.add_button, self.remove_button):
            row.addWidget(widget, 1 if widget is self.entry else 0)
        layout.addWidget(self.list)
        layout.addLayout(row)
        self._update()

    def values(self):
        return [self.list.item(index).text().strip() for index in range(self.list.count())
                if self.list.item(index).text().strip()]

    def setValues(self, values):
        self.list.blockSignals(True)
        self.list.clear()
        for value in values or ():
            self._append(str(value))
        self.list.blockSignals(False)
        self._update()

    def text(self):
        return ', '.join(self.values())

    def setText(self, text):
        self.setValues([part.strip() for part in str(text or '').split(',') if part.strip()])

    def clear(self):
        self.setValues([])
        self.entry.clear()

    def _append(self, value):
        from PySide6.QtWidgets import QListWidgetItem
        value = value.strip()
        if not value or value in self.values():
            return False
        item = QListWidgetItem(value)
        item.setFlags(item.flags() | Qt.ItemFlag.ItemIsEditable)
        self.list.addItem(item)
        return True

    def add_entry(self):
        if self._append(self.entry.text()):
            self.entry.clear()
            self.changed.emit()
        self._update()

    def remove_selected(self):
        for item in self.list.selectedItems():
            self.list.takeItem(self.list.row(item))
        self.changed.emit()
        self._update()

    def _renamed(self, item):
        value = item.text().strip()
        others = [self.list.item(i).text().strip() for i in range(self.list.count()) if self.list.item(i) is not item]
        if not value or value in others:
            self.list.takeItem(self.list.row(item))
        self.changed.emit()

    def _update(self):
        self.add_button.setEnabled(bool(self.entry.text().strip()))
        self.remove_button.setEnabled(bool(self.list.selectedItems()))
        self.list.setVisible(self.list.count() > 0)
