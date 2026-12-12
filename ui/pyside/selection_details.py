"""Qt list selection with a detail pane rebuilt for the selected item."""

# ----------------------------------------------------------------------------------------------------------------------
# AUTHORSHIP INFORMATION - THIS FILE BELONGS TO MARC-ANDRE VOYER HELPER FUNCTIONS CODEBASE

__author__ = 'Marc-André Voyer'
__copyright__ = 'Copyright (C) 2020-2026, Marc-André Voyer'
__license__ = "MIT License"
__maintainer__ = 'Marc-André Voyer'
__email__ = 'marcandre.voyer@gmail.com'
__status__ = 'Production'

# ----------------------------------------------------------------------------------------------------------------------

from . import QBoxLayout, QGroupBox, QHBoxLayout, QListWidget, QPushButton, QSizePolicy, QVBoxLayout, QWidget


class SelectionDetails(QGroupBox):
    """Host a list and details built by `show_details(entry)` on the GUI thread.

    The list sits beside the details when there is room and above them in a
    narrow panel, so the section never forces its container to scroll sideways.
    """
    STACK_BELOW = 380

    def __init__(self, title, show_details, parent=None, *, list_header=None,
                 list_width=(150, 240)):
        super().__init__(title, parent)
        self._entries = ()
        self._show_details = show_details

        self.selection_list = QListWidget()
        minimum_width, maximum_width = list_width
        self.selection_list.setMinimumWidth(minimum_width)
        self.selection_list.setMaximumWidth(maximum_width)
        self._list_width = maximum_width
        # Ignored lets the host shrink this section; resizeEvent then stacks it.
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        list_panel = QWidget()
        list_layout = QVBoxLayout(list_panel)
        list_layout.setContentsMargins(0, 0, 0, 0)
        list_layout.setSpacing(6)
        if list_header is not None:
            list_layout.addWidget(list_header)
        list_layout.addWidget(self.selection_list, 1)

        details = QWidget()
        self.details_layout = QVBoxLayout(details)
        self.details_layout.setContentsMargins(0, 0, 0, 0)
        self.details_layout.setSpacing(8)

        layout = self._layout = QHBoxLayout(self)
        layout.setSpacing(12)
        layout.addWidget(list_panel)
        layout.addWidget(details, 1)
        self.selection_list.currentRowChanged.connect(self._select_row)

    @property
    def stacked(self):
        return self._layout.direction() == QBoxLayout.Direction.TopToBottom

    def _arrange(self, width):
        stacked = width < self.STACK_BELOW
        if stacked == self.stacked:
            return
        self._layout.setDirection(QBoxLayout.Direction.TopToBottom if stacked else QBoxLayout.Direction.LeftToRight)
        self.selection_list.setMaximumWidth(16777215 if stacked else self._list_width)
        self._fit_list_height()

    def _fit_list_height(self):
        if not self.stacked:
            self.selection_list.setMaximumHeight(16777215)
            return
        rows = max(1, self.selection_list.count())
        row = self.selection_list.sizeHintForRow(0) if self.selection_list.count() else 24
        frame = self.selection_list.frameWidth() * 2
        self.selection_list.setMaximumHeight(min(160, rows * max(row, 1) + frame + 4))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._arrange(event.size().width())

    def set_entries(self, entries, *, label):
        """Replace the list and select the first entry, if present."""
        entries = tuple(entries)
        labels = [label(entry) for entry in entries]
        self.selection_list.clear()
        self._entries = entries
        self.selection_list.addItems(labels)
        self._fit_list_height()
        if entries:
            self.selection_list.setCurrentRow(0)

    def _select_row(self, row):
        while self.details_layout.count():
            item = self.details_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.hide()
                widget.deleteLater()
        if 0 <= row < len(self._entries):
            self._show_details(self._entries[row])
            self.details_layout.addStretch()

    def add_detail_action(self, label, callback, *, enabled=True, tooltip=''):
        """Add a button that calls a no-argument action for the selected entry."""
        button = QPushButton(label)
        button.setEnabled(enabled)
        button.setToolTip(tooltip)
        button.clicked.connect(lambda: callback())
        self.details_layout.addWidget(button)
        return button
