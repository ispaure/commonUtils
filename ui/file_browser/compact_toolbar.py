"""Opt-in overflow for the shared desktop browser controls."""

from .. import pyside as qt


class CompactBrowserToolbar(qt.QObject):
    def __init__(self, browser, *, include_view_modes=True):
        super().__init__(browser)
        self.browser = browser
        self.row = row = browser.workspace_controls
        selector = browser.view_selector
        preview = getattr(browser, 'preview_toggle', None)
        extra = (browser.folder_size_button, selector, preview, getattr(selector, 'storage_controls', None))
        inline = self.inline = qt.QWidget(browser)
        inline.setSizePolicy(qt.QSizePolicy.Policy.Ignored, qt.QSizePolicy.Policy.Fixed)
        layout = qt.QHBoxLayout(inline)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(row.spacing())
        index = row.indexOf(browser.folder_size_button)
        for widget in extra:
            if widget is not None and row.indexOf(widget) >= 0:
                hidden = widget.isHidden()
                row.removeWidget(widget)
                layout.addWidget(widget)
                widget.setVisible(not hidden)
        row.insertWidget(index, inline)

        self.more = qt.QToolButton(browser)
        self.more.setText('…')
        self.more.setToolTip('Browser view options')
        self.more.setAccessibleName('Browser view options')
        self.more.setPopupMode(qt.QToolButton.ToolButtonPopupMode.InstantPopup)
        menu = qt.QMenu(self.more)
        self.more.setMenu(menu)
        row.insertWidget(index + 1, self.more)
        if include_view_modes:
            for mode, button in selector.buttons.items():
                action = menu.addAction(button.toolTip(), lambda checked=False, mode=mode: selector.setCurrentIndex(mode))
                action.setCheckable(True)
                menu.aboutToShow.connect(lambda mode=mode, action=action, button=button:
                                         self._update_action(action, selector.currentIndex() == mode, button.isEnabled()))
        if preview is not None:
            action = menu.addAction('Selection Preview', preview.toggle)
            action.setCheckable(True)
            menu.aboutToShow.connect(lambda: self._update_action(
                action, preview.isChecked(), self.side_preview and not preview.isHidden()))
        self._add_size_control(menu, browser.folder_size_button.slider)
        browser.splitter.setSizePolicy(qt.QSizePolicy.Policy.Ignored, qt.QSizePolicy.Policy.Expanding)
        self.side_preview = True
        self.more.hide()
        browser.installEventFilter(self)
        self.refresh()

    @staticmethod
    def _update_action(action, checked, enabled):
        action.setChecked(checked)
        action.setEnabled(enabled)

    def _add_size_control(self, menu, slider):
        menu.addSeparator()
        item = qt.QWidgetAction(menu)
        control = qt.QWidget(menu)
        row = qt.QHBoxLayout(control)
        row.addWidget(qt.QLabel('Icon size', control))
        value = qt.QSlider(qt.Qt.Orientation.Horizontal, control)
        value.setRange(slider.minimum(), slider.maximum())
        value.setValue(slider.value())
        value.setAccessibleName('Icon size percentage')
        value.valueChanged.connect(slider.setValue)
        slider.valueChanged.connect(value.setValue)
        row.addWidget(value)
        item.setDefaultWidget(control)
        menu.addAction(item)
        menu.aboutToShow.connect(lambda: item.setEnabled(slider.isEnabled()))

    def eventFilter(self, watched, event):
        if event.type() in (qt.QEvent.Type.Resize, qt.QEvent.Type.LayoutRequest, qt.QEvent.Type.Show):
            self.refresh()
        return False

    def refresh(self):
        browser = self.browser
        widths = [self.inline.layout().sizeHint().width()]
        for index in range(self.row.count()):
            item = self.row.itemAt(index)
            if item.widget() not in (self.inline, self.more) and not item.isEmpty():
                widths.append(item.minimumSize().width())
        inline_width = sum(widths) + (len(widths) - 1) * self.row.spacing()
        overflow = browser.width() < inline_width
        if self.inline.isHidden() != overflow:
            self.inline.setVisible(not overflow)
            self.more.setVisible(overflow)
        # Leave room for the file list rather than truncating a visible sidebar.
        preview = getattr(browser, 'preview_panel', None)
        if preview is None:
            return
        preview_width = max(220, preview.minimumSizeHint().width())
        side_preview = browser.width() >= max(300, browser.files_panel.minimumSizeHint().width()) + preview_width + 24
        if side_preview != self.side_preview:
            self.side_preview = side_preview
            if hasattr(browser, '_update_preview_visibility'):
                browser._update_preview_visibility(bool(browser.selected_objects()))
            elif browser.preview is not None:
                browser.preview.request()
