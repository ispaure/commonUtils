"""Keep Toga's reusable UITableView cells, adding browser row semantics."""

# ----------------------------------------------------------------------------------------------------------------------
# AUTHORSHIP INFORMATION - THIS FILE BELONGS TO MARC-ANDRE VOYER HELPER FUNCTIONS CODEBASE

__author__ = 'Marc-André Voyer'
__copyright__ = 'Copyright (C) 2020-2026, Marc-André Voyer'
__license__ = "MIT License"
__maintainer__ = 'Marc-André Voyer'
__email__ = 'marcandre.voyer@gmail.com'
__status__ = 'Production'

# ----------------------------------------------------------------------------------------------------------------------

from rubicon.objc import objc_method, ObjCInstance, ObjCBlock
from toga_iOS.widgets.detailedlist import DetailedList, TogaTableViewController
from toga_iOS.libs import UITableViewCell, UITableViewCellStyleSubtitle, UIView

from .objc_properties import is_hidden, set_hidden

_row_action_type = None
_file_cell_type = None
_ACCESSORY_CAPTION_TAG = 9183


def _superview(view):
    parent = view.superview
    return parent() if callable(parent) else parent


def _layout_action_labels(cell):
    """Use a small visual gap instead of UIKit's accessory gutter."""
    button = cell.accessoryView
    if button is None:
        return
    from rubicon.objc import CGRect
    trailing = 4
    view = _superview(cell)
    while view is not None:
        if hasattr(view, 'showsVerticalScrollIndicator'):
            indicator = view.showsVerticalScrollIndicator
            indicator = indicator() if callable(indicator) else indicator
            if indicator and view.contentSize.height > view.bounds.size.height:
                trailing = 8
            break
        view = _superview(view)
    frame = button.frame
    button_x = max(0, float(cell.bounds.size.width) - float(cell.safeAreaInsets.right)
                   - trailing - float(frame.size.width))
    button.frame = CGRect((button_x, frame.origin.y),
                          (frame.size.width, frame.size.height))
    content = cell.contentView
    frame = content.frame
    right = button_x - float(frame.origin.x) - 4
    content.frame = CGRect((frame.origin.x, frame.origin.y),
                           (max(0, right), frame.size.height))
    for label in (cell.textLabel, cell.detailTextLabel):
        frame = label.frame
        label.frame = CGRect((frame.origin.x, frame.origin.y),
                             (max(0, right - float(frame.origin.x)), frame.size.height))


def layout_two_line_title(cell):
    """Measure after accessory and tree gutters have assigned the final width."""
    from rubicon.objc import CGRect
    original, subtitle = cell.textLabel, cell.detailTextLabel
    title = cell.wrapping_title
    title.font = original.font
    title.textColor = original.textColor
    title.highlightedTextColor = original.highlightedTextColor
    title.highlighted = cell.isHighlighted()
    frame = original.frame
    width = float(frame.size.width)
    height = float(cell.contentView.bounds.size.height)
    if width <= 0 or height <= 0:
        return
    caption_height = float(subtitle.font.lineHeight) + 4 if subtitle.text else 0
    title_height = max(0, height - caption_height)
    title.frame = CGRect((frame.origin.x, 0), (width, title_height))
    if caption_height:
        subtitle.frame = CGRect((frame.origin.x, title_height), (width, caption_height))


def _new_file_cell():
    global _file_cell_type
    if _file_cell_type is None:
        from rubicon.objc import send_super, objc_property
        class CommonUtilsFileCell(UITableViewCell):
            tree_owner = objc_property(object)
            tree_row = objc_property(object)
            tree_disclosure = objc_property(object)
            tree_drag = objc_property(object)
            tree_drop = objc_property(object)
            tree_icon_tap = objc_property(object)
            wrapping_title = objc_property(object)

            @objc_method
            def layoutSubviews(self) -> None:
                send_super(__class__, self, 'layoutSubviews')
                _layout_action_labels(self)
                if self.tree_owner is not None:
                    from .recycled_tree_ios import layout
                    layout(self)
                if self.wrapping_title is not None:
                    layout_two_line_title(self)
        _file_cell_type = CommonUtilsFileCell
    cell = _file_cell_type.alloc()
    # Rubicon stores `object` properties in py_object-backed ivars. UIKit's
    # zeroed memory is NULL, not Python None; initialize before UIKit can enter
    # layout or before the binder inspects any optional tree control.
    for name in ('tree_owner', 'tree_row', 'tree_disclosure', 'tree_drag', 'tree_drop', 'tree_icon_tap', 'wrapping_title'):
        setattr(cell, name, None)
    return cell.initWithStyle(
        UITableViewCellStyleSubtitle, reuseIdentifier='file-row')


def _row_image(interface, row):
    indicators = getattr(interface, 'selection_indicators', None)
    if indicators is not None:
        return indicators[row.index in interface.checked_indices]
    return row.icon._impl.native if row.icon is not None else None


def _bind_accessory_caption(interface, button, row):
    caption, role = getattr(row, 'accessory_caption', ('', 'muted'))
    label = button.viewWithTag(_ACCESSORY_CAPTION_TAG)
    label.text = caption
    set_hidden(label, not caption)
    if caption:
        label.textColor = interface.appearance.apple_color(role)
    name = interface._primary_action + ' ' + row.title
    button.accessibilityLabel = f'{name}, {caption}' if caption else name
    button.setNeedsLayout()


def _bind_actions(interface, cell, row):
    """A visible contextual control; a normal row tap continues to open."""
    apple_color = interface.appearance.apple_color
    if (getattr(interface, 'selection_indicators', None) is not None
            or not getattr(interface, '_primary_action', None)
            or not getattr(getattr(interface, '_impl', None), 'primary_action_enabled', False)):
        _clear_actions(cell)
        cell.accessoryView = None
        return
    global _row_action_type
    from rubicon.objc import ObjCClass, objc_property, SEL, CGRect, CGPoint, Block, objc_id, ns_from_py, send_super
    import weakref
    if _row_action_type is None:
        class FileRowAction(ObjCClass('UIButton')):
            owner = objc_property(object)
            row = objc_property(object)
            menu_provider_block = objc_property(object)

            @objc_method
            def layoutSubviews(self) -> None:
                send_super(__class__, self, 'layoutSubviews')
                label = self.viewWithTag(_ACCESSORY_CAPTION_TAG)
                if label is None:
                    return
                middle = float(self.bounds.size.height) / 2
                offset = 8 if not is_hidden(label) else 0
                if offset:
                    height = 16
                    label.frame = CGRect((0, middle - offset - height / 2), (self.bounds.size.width, height))
                title = self.titleLabel
                frame = title.frame
                y = middle + offset - frame.size.height / 2
                title.frame = CGRect((frame.origin.x, y), (frame.size.width, frame.size.height))

            @objc_method
            def pointInside_withEvent_(self, point: CGPoint, event: ObjCInstance) -> bool:
                # Keep the hit area inside the reserved accessory slot so it
                # cannot overlap the filename or a neighboring row.
                bounds = self.bounds
                return (0 <= point.x <= float(bounds.size.width)
                        and 0 <= point.y <= float(bounds.size.height))

            @objc_method
            def selectRow_(self, sender) -> None:
                owner, row = self.owner(), self.row
                if (owner is not None and owner.enabled and row is not None
                        and row.index < len(owner.data) and owner.data[row.index] is row):
                    if getattr(owner, 'menu_provider', None) is None:
                        owner.on_primary_action(row=row)
        _row_action_type = FileRowAction
    button = cell.accessoryView
    if button is None:
        height = interface.appearance.row_height
        width = 44 if interface.appearance.title_lines == 2 else height
        button = _row_action_type.alloc().initWithFrame(CGRect((0, 0), (width, height)))
        button.setTitle('⋯', forState=0)
        button.titleLabel.font = ObjCClass('UIFont').systemFontOfSize(24)
        caption = ObjCClass('UILabel').alloc().init()
        caption.tag = _ACCESSORY_CAPTION_TAG
        caption.font = ObjCClass('UIFont').boldSystemFontOfSize(12)
        caption.textAlignment = 1
        caption.isAccessibilityElement = False
        caption.userInteractionEnabled = False
        button.addSubview(caption)
        button.addTarget(button, action=SEL('selectRow:'), forControlEvents=1 << 6)
        cell.accessoryView = button
    button.owner, button.row = weakref.ref(interface), row
    if getattr(interface, 'menu_provider', None) is not None:
        # Resolve on every opening: reusable cells must never cache another
        # row's commands or a previous credential generation.
        def provide(completion):
            completion = ObjCInstance(completion).copy()
            owner = button.owner()
            current = button.row
            async def load():
                # ObjCBlock stores only a pointer. Keep the copied Objective-C
                # owner in this coroutine until the asynchronous load completes.
                complete = ObjCBlock(completion, None, objc_id)
                if (owner is None or not owner.enabled or current is None or button.row is not current
                        or current.index >= len(owner.data) or owner.data[current.index] is not current):
                    complete(ns_from_py([]))
                    return
                try:
                    children = await owner.menu_provider(current)
                    complete(ns_from_py(children if button.row is current else []))
                except Exception:
                    complete(ns_from_py([]))
                    raise
            import toga
            toga.App.app.loop.create_task(load())
        button.menu_provider_block = Block(provide, None, objc_id)
        deferred = ObjCClass('UIDeferredMenuElement').elementWithUncachedProvider(button.menu_provider_block)
        button.menu = ObjCClass('UIMenu').menuWithTitle('', children=[deferred])
        button.showsMenuAsPrimaryAction = True

    _bind_accessory_caption(interface, button, row)
    button.setTitleColor(apple_color('accent'), forState=0)
    button.enabled = interface.enabled
    cell.isAccessibilityElement = False


def _clear_actions(cell):
    button = getattr(cell, 'accessoryView', None)
    if button is not None:
        button.row = None
        button.menu = None
        button.showsMenuAsPrimaryAction = False
        button.menu_provider_block = None
        button.accessibilityLabel = ''
        caption = button.viewWithTag(_ACCESSORY_CAPTION_TAG)
        caption.text = ''
        set_hidden(caption)


def _bind_separator(cell, *, last, color):
    """Own the between-row line without changing UIKit's text layout insets."""
    line = cell.viewWithTag(7421)
    if line is None:
        line = UIView.alloc().init()
        line.tag = 7421
        line.setUserInteractionEnabled(False)
        # The cell spans the accessory slot. UIKit narrows contentView to
        # reserve space for the menu, so anchor the divider to the whole row.
        line.translatesAutoresizingMaskIntoConstraints = False
        cell.addSubview(line)
        line.leadingAnchor.constraintEqualToAnchor(cell.leadingAnchor, constant=12).active = True
        line.trailingAnchor.constraintEqualToAnchor(cell.trailingAnchor, constant=-12).active = True
        line.bottomAnchor.constraintEqualToAnchor(cell.bottomAnchor).active = True
        line.heightAnchor.constraintEqualToConstant(1).active = True
    line.backgroundColor = color
    line.setHidden(last)


def _bind_selection(interface, cell):
    appearance = interface.appearance
    color = appearance.apple_color
    roles = getattr(appearance, 'contrast_selection', None)
    active = roles is not None and appearance.high_contrast()
    cell.selectedBackgroundView.backgroundColor = color(roles[0] if active else 'hover')
    if roles is not None:
        selected = color(roles[1]) if active else None
        for label in (cell.textLabel, cell.detailTextLabel, cell.wrapping_title):
            if label is not None:
                label.highlightedTextColor = selected if active else label.textColor


def _bind_file_cell(interface, cell, index):
    apple_color = interface.appearance.apple_color
    from rubicon.objc import UIEdgeInsets
    row = interface.data[index]
    cell.textLabel.text = row.title
    cell.detailTextLabel.text = row.subtitle
    cell.imageView.image = _row_image(interface, row)
    cell.accessoryType = 1 if row.folder else 0
    cell.textLabel.lineBreakMode = 5  # Middle truncation for the standard cell.
    if interface.appearance.title_lines == 2 and cell.wrapping_title is None:
        from rubicon.objc import ObjCClass
        label = ObjCClass('UILabel').alloc().init()
        label.numberOfLines = 2
        label.lineBreakMode = 4
        label.isAccessibilityElement = False
        cell.contentView.addSubview(label)
        cell.wrapping_title = label
        cell.textLabel.alpha = 0
    selecting = getattr(interface, 'selection_indicators', None) is not None
    cell.isAccessibilityElement = selecting
    cell.accessibilityLabel = row.title + ('. Folder' if row.folder else '. ' + interface.row_kind)
    if selecting:
        cell.accessibilityValue = 'Selected' if row.index in interface.checked_indices else 'Not selected'
    else:
        cell.accessibilityValue = None
    cell.backgroundColor = apple_color('surface')
    # Only the outer corners belong to the group; recycled middle cells must
    # lose any corner mask left over from a previous first/last row.
    cell.layer.cornerRadius = 16
    cell.layer.maskedCorners = (3 if index == 0 else 0) | (12 if index == len(interface.data) - 1 else 0)
    cell.layer.masksToBounds = True
    # UIKit also uses the separator's leading inset to lay out cell content.
    # Use the outer gutter here; adding an icon slot shifts the image and text
    # a second time. The image's point size already reserves its own space.
    cell.preservesSuperviewLayoutMargins = False
    cell.layoutMargins = UIEdgeInsets(0, 12, 0, 12)
    cell.separatorInset = UIEdgeInsets(0, 12, 0, 12)
    _bind_separator(cell, last=index == len(interface.data) - 1, color=apple_color('border'))
    cell.textLabel.textColor = apple_color('muted' if getattr(row, 'hidden', False) else 'text')
    cell.textLabel.highlightedTextColor = cell.textLabel.textColor
    cell.detailTextLabel.textColor = apple_color('muted')
    _bind_selection(interface, cell)
    _bind_actions(interface, cell, row)
    interface.row_visible(index)
    # A cached visible-row callback may have supplied its image synchronously.
    cell.imageView.image = _row_image(interface, row)
    if getattr(interface, 'tree_actions', None) is not None:
        from .recycled_tree_ios import bind
        interface._impl._tree_cells[cell.ptr.value] = cell
        bind(interface, cell, row)
    if interface.appearance.title_lines == 2:
        label = cell.wrapping_title
        if getattr(row, 'tree_landing', False):
            label.attributedText = cell.textLabel.attributedText
        else:
            label.text = row.title
        cell.setNeedsLayout()


class FileTableController(TogaTableViewController):
    @objc_method
    def tableView_didSelectRowAtIndexPath_(self, tableView, indexPath):
        if getattr(self.interface, 'tree_actions', None) is not None:
            from .recycled_tree_ios import current
            cell = tableView.cellForRowAtIndexPath(indexPath)
            if cell is None or current(cell.tree_owner, cell.tree_row) is None:
                return
        self.interface.on_select()

    @objc_method
    def gestureRecognizerShouldBegin_(self, gesture) -> bool:
        return (self.interface.enabled and self.impl.primary_action_enabled
                and getattr(self.interface, 'menu_provider', None) is None)

    @objc_method
    def holdRow_(self, gesture) -> None:
        # Resolve the live cell when the hold begins; never keep a recycled index.
        if gesture.state != 1 or not self.interface.enabled:
            return
        path = self.tableView.indexPathForRowAtPoint(gesture.locationInView(self.tableView))
        if path is None:
            return
        cell = self.tableView.cellForRowAtIndexPath(path)
        button = cell.accessoryView if cell is not None else None
        if button is not None and getattr(self.interface, 'menu_provider', None) is None:
            button.selectRow_(button)

    @objc_method
    def tableView_didEndDisplayingCell_forRowAtIndexPath_(self, tableView, cell, indexPath):
        # A delayed retirement notification can arrive after UIKit has already
        # associated this reusable cell with a live row. Never erase that row.
        if tableView.indexPathForCell(cell) is not None:
            return
        cell.textLabel.text = ''
        cell.detailTextLabel.text = ''
        cell.imageView.image = None
        cell.accessibilityLabel = ''
        _clear_actions(cell)
        if getattr(cell, 'tree_owner', None) is not None:
            from .recycled_tree_ios import clear
            clear(cell)

    @objc_method
    def tableView_willDisplayCell_forRowAtIndexPath_(self, tableView, cell, indexPath):
        # Restoring the window root after unlocking can redisplay a retained
        # cell without asking cellForRowAtIndexPath to populate it again.
        _bind_file_cell(self.interface, cell, indexPath.row)

    @objc_method
    def tableView_cellForRowAtIndexPath_(self, tableView, indexPath):
        cell = tableView.dequeueReusableCellWithIdentifier('file-row')
        if cell is None:
            cell = _new_file_cell()
            cell.selectedBackgroundView = UIView.alloc().init()
        _bind_file_cell(self.interface, cell, indexPath.row)
        return cell


class IOSFileList(DetailedList):
    def change_source(self, source):
        # UIKit queries row count when the footer is assigned. Wait until Toga
        # has published its initial data source instead of doing this in create.
        if self.native.tableFooterView is None:
            self.native.tableFooterView = UIView.alloc().init()
        super().change_source(source)

    def refresh_palette(self):
        for cell in self.native.visibleCells:
            _bind_selection(self.interface, cell)
            button = cell.accessoryView
            if button is not None and button.row is not None:
                _bind_accessory_caption(self.interface, button, button.row)

    def set_enabled(self, enabled):
        self.native.userInteractionEnabled = bool(enabled)

    def source_change(self, *, item):
        if item.index >= len(self.interface.data) or self.interface.data[item.index] is not item:
            return
        from toga_iOS.libs import NSIndexPath
        cell = self.native.cellForRowAtIndexPath(NSIndexPath.indexPathForRow(item.index, inSection=0))
        if cell is not None:
            cell.imageView.image = _row_image(self.interface, item)
            button = cell.accessoryView
            if button is not None and button.row is item:
                _bind_accessory_caption(self.interface, button, item)
            cell.setNeedsLayout()

    def refresh_selection_indicators(self, indices=None):
        paths = self.native.indexPathsForVisibleRows
        for path in paths if paths is not None else ():
            index = int(path.row)
            if (indices is None or index in indices) and 0 <= index < len(self.interface.data):
                cell = self.native.cellForRowAtIndexPath(path)
                if cell is not None:
                    _bind_file_cell(self.interface, cell, index)
                    cell.setNeedsLayout()

    def get_vertical_position(self):
        return max(0, float(self.native.contentOffset.y + self.native.adjustedContentInset.top))

    def get_max_vertical_position(self):
        self.native.layoutIfNeeded()
        return max(0, float(self.native.contentSize.height - self.native.bounds.size.height
                            + self.native.adjustedContentInset.top + self.native.adjustedContentInset.bottom))

    def set_vertical_position(self, value):
        from rubicon.objc import CGPoint
        self.native.layoutIfNeeded()
        position = min(max(0, value), self.get_max_vertical_position())
        self.native.setContentOffset(CGPoint(self.native.contentOffset.x,
            position - self.native.adjustedContentInset.top), animated=False)

    def primary_action_handler(self, index):
        row = self.interface.data[index]
        def selected(action: ObjCInstance, view: ObjCInstance, completion: ObjCInstance) -> None:
            self.interface.on_primary_action(row=row)
            ObjCBlock(completion, None, bool)(True)
        return selected

    def create(self):
        # Same Toga backend contract, with a UITableViewController subclass.
        self.native_controller = FileTableController.alloc().init()
        self.native_controller.interface = self.interface
        self.native_controller.impl = self
        self._tree_cells = {}
        self.native = self.native_controller.tableView
        # The destination container already lays out below the navigation bar.
        # A retained parent table can inherit UIKit's full bar inset during a
        # pop, briefly shifting its rows down before the live browser returns.
        self.native.contentInsetAdjustmentBehavior = 2  # Never
        self.native.delegate = self.native_controller
        from rubicon.objc import ObjCClass, SEL
        self.hold_gesture = ObjCClass('UILongPressGestureRecognizer').alloc().initWithTarget(
            self.native_controller, action=SEL('holdRow:'))
        self.hold_gesture.delegate = self.native_controller
        self.native.addGestureRecognizer(self.hold_gesture)
        self.native.rowHeight = self.interface.appearance.row_height
        self.native.keyboardDismissMode = 1
        from rubicon.objc import UIEdgeInsets
        self.native.backgroundColor = self.interface.appearance.apple_color('transparent')
        self.native.separatorColor = self.interface.appearance.apple_color('transparent')
        self.native.separatorStyle = 0  # App-owned lines only between rows.
        self.native.separatorInset = UIEdgeInsets(0, 12, 0, 12)
        self.primary_action_enabled = self.secondary_action_enabled = False
        self.add_constraints()

    def prepare_source_change(self):
        actions = getattr(self.interface, 'tree_actions', None)
        if actions is not None:
            actions.end_drag()
        # Cells from a hidden/detached tree may still be retained by UIKit.
        # Scrub every cell bound to the old tree before publishing its successor.
        cells = getattr(self, '_tree_cells', {})
        for cell in list(cells.values()):
            from .recycled_tree_ios import clear
            cell.textLabel.text = cell.detailTextLabel.text = ''
            cell.imageView.image = None
            cell.accessibilityLabel = ''
            _clear_actions(cell)
            clear(cell)
        cells.clear()
        # Inspect visible cells before the interface replaces its source. Asking
        # UIKit for them afterward can bind old indexes against the new source.
        if self.native.window is None:
            return
        for cell in self.native.visibleCells:
            cell.textLabel.text = ''
            cell.detailTextLabel.text = ''
            cell.imageView.image = None
            cell.accessibilityLabel = ''
            _clear_actions(cell)
        selected = self.native.indexPathForSelectedRow
        if selected is not None:
            self.native.deselectRowAtIndexPath(selected, animated=False)
