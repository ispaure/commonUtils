"""UIKit row lifecycle checks without requiring an iOS runtime."""

# ----------------------------------------------------------------------------------------------------------------------
# AUTHORSHIP INFORMATION - THIS FILE BELONGS TO MARC-ANDRE VOYER HELPER FUNCTIONS CODEBASE

__author__ = 'Marc-André Voyer'
__copyright__ = 'Copyright (C) 2020-2026, Marc-André Voyer'
__license__ = "MIT License"
__maintainer__ = 'Marc-André Voyer'
__email__ = 'marcandre.voyer@gmail.com'
__status__ = 'Production'

# ----------------------------------------------------------------------------------------------------------------------

from commonUtils.testing.stages import TestStage

TEST_STAGE = TestStage.REGRESSION
import importlib.util
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch


class Separator:
    # UIKit exposes setHidden/isHidden, not a Python `hidden` field.
    __slots__ = ('_hidden', 'backgroundColor')

    def setHidden(self, value):
        self._hidden = value

    def isHidden(self):
        return self._hidden


class RubiconLabel:
    """A UILabel as Rubicon sees it: `label.hidden = x` only sets a Python attribute."""

    def __init__(self):
        self.text, self._native_hidden = '', False

    def setHidden_(self, value):
        self._native_hidden = bool(value)

    def isHidden(self):
        return self._native_hidden


class IOSFileListLifecycleTests(unittest.TestCase):
    def setUp(self):
        # Run the production delegate methods; only the Objective-C bridge and
        # native cell objects are replaced for host-side lifecycle simulation.
        path = Path(__file__).parents[2] / 'ui/native/recycled_list_ios.py'
        modules = {
            'rubicon.objc': SimpleNamespace(objc_method=lambda method: method, ObjCInstance=object, ObjCBlock=Mock(),
                                          UIEdgeInsets=lambda *values: values, CGRect=lambda *values: values),
            'toga_iOS.widgets.detailedlist': SimpleNamespace(DetailedList=object, TogaTableViewController=object),
            'toga_iOS.libs': SimpleNamespace(UITableViewCell=Mock(), UITableViewCellStyleSubtitle=1, UIView=Mock()),
        }
        spec = importlib.util.spec_from_file_location('commonUtils.ui.native._ios_list_lifecycle_test', path)
        module = importlib.util.module_from_spec(spec)
        bridge = patch.dict('sys.modules', modules)
        bridge.start()
        self.addCleanup(bridge.stop)
        spec.loader.exec_module(module)
        self.controller = module.FileTableController()
        self.icon = object()
        self.row = SimpleNamespace(title='Documents', subtitle='Folder details', folder=True,
                                   icon=SimpleNamespace(_impl=SimpleNamespace(native=self.icon)))
        self.interface = self.controller.interface = SimpleNamespace(
            data=[self.row], row_kind='File', row_visible=Mock(),
            appearance=SimpleNamespace(apple_color=lambda role: role, title_lines=1, row_height=48, icon_size=28))
        self.cell = SimpleNamespace(textLabel=SimpleNamespace(text=''), detailTextLabel=SimpleNamespace(text=''),
                                    imageView=SimpleNamespace(image=None), accessibilityLabel='', layer=SimpleNamespace(),
                                    selectedBackgroundView=SimpleNamespace(backgroundColor=None))
        self.separator = Separator()
        self.cell.viewWithTag = Mock(return_value=self.separator)
        self.table = Mock()
        self.table.dequeueReusableCellWithIdentifier.return_value = self.cell
        self.table.indexPathForCell.return_value = None
        self.index = SimpleNamespace(row=0)

    def bind(self):
        return self.controller.tableView_cellForRowAtIndexPath_(self.table, self.index)

    def test_python_backed_cell_properties_are_initialized_before_uikit_can_read_them(self):
        import ctypes
        namespace = self.controller.tableView_cellForRowAtIndexPath_.__globals__
        names = ('tree_owner', 'tree_row', 'tree_disclosure', 'tree_drag', 'tree_drop', 'tree_icon_tap')

        class NativeProperty:
            def __set_name__(self, owner, name):
                self.name = name

            def __get__(self, instance, owner):
                if instance is None:
                    return self
                # Rubicon's object-property getter unboxes py_object-backed
                # ivars. An unassigned, zeroed slot raises PyObject-is-NULL.
                return instance.__dict__.get(self.name, ctypes.py_object()).value

            def __set__(self, instance, value):
                instance.__dict__[self.name] = ctypes.py_object(value)

        class Cell:
            @classmethod
            def alloc(cls):
                return cls()

            def initWithStyle(self, style, *, reuseIdentifier):
                # UIKit may enter layout during initialization, before the
                # factory returns to the binder. All optional fields must be
                # Python None already, not an Objective-C NULL pointer.
                self.initial = {name: getattr(self, name) for name in names}
                return self

        bridge = SimpleNamespace(send_super=Mock(), objc_property=lambda kind: NativeProperty())
        with patch.dict(namespace, {'UITableViewCell': Cell, '_file_cell_type': None}), \
                patch.dict('sys.modules', {'rubicon.objc': bridge}):
            cell = namespace['_new_file_cell']()
        self.assertEqual(cell.initial, dict.fromkeys(names))

    def test_hidden_text_and_selected_text_reset_when_a_cell_is_reused(self):
        self.row.hidden = True
        self.bind()
        self.assertEqual(self.cell.textLabel.textColor, 'muted')
        self.assertEqual(self.cell.textLabel.highlightedTextColor, 'muted')
        self.row.hidden = False
        self.bind()
        self.assertEqual(self.cell.textLabel.textColor, 'text')
        self.assertEqual(self.cell.textLabel.highlightedTextColor, 'text')

    def test_host_selection_roles_apply_and_revert_with_the_skin(self):
        appearance = self.interface.appearance
        appearance.contrast_selection = ('selected_fill', 'selected_ink')
        appearance.high_contrast = lambda: True
        self.cell.wrapping_title = None
        self.bind()
        self.assertEqual(self.cell.selectedBackgroundView.backgroundColor, 'selected_fill')
        self.assertEqual(self.cell.textLabel.highlightedTextColor, 'selected_ink')
        appearance.high_contrast = lambda: False
        self.bind()
        self.assertEqual(self.cell.selectedBackgroundView.backgroundColor, 'hover')
        self.assertEqual(self.cell.textLabel.highlightedTextColor, 'text')

    def test_accessory_caption_is_hidden_in_uikit_while_empty(self):
        namespace = self.controller.tableView_cellForRowAtIndexPath_.__globals__
        bind, clear = namespace['_bind_accessory_caption'], namespace['_clear_actions']
        label = RubiconLabel()
        button = SimpleNamespace(viewWithTag=lambda tag: label, setNeedsLayout=Mock(), accessibilityLabel='')
        interface = SimpleNamespace(_primary_action='Actions',
                                    appearance=SimpleNamespace(apple_color=lambda role: role))
        bind(interface, button, SimpleNamespace(title='Book.epub', accessory_caption=('42%', 'accent')))
        self.assertFalse(label.isHidden())
        self.assertEqual((label.text, label.textColor), ('42%', 'accent'))
        bind(interface, button, SimpleNamespace(title='Notes.md'))
        self.assertTrue(label.isHidden(), 'an empty caption is hidden in UIKit, not only in Python')
        bind(interface, button, SimpleNamespace(title='Book.epub', accessory_caption=('42%', 'accent')))
        clear(SimpleNamespace(accessoryView=button))
        self.assertEqual(label.text, '')
        self.assertTrue(label.isHidden(), 'a recycled accessory hides its caption in UIKit')

    def test_tree_selection_rejects_retired_cell_before_dispatch(self):
        self.interface.tree_actions = object()
        self.interface.on_select = Mock()
        self.cell.tree_owner, self.cell.tree_row = lambda: self.interface, self.row
        self.table.cellForRowAtIndexPath.return_value = self.cell
        check = Mock(return_value=None)
        with patch.dict('sys.modules', {'commonUtils.ui.native.recycled_tree_ios':
                                        SimpleNamespace(current=check)}):
            self.controller.tableView_didSelectRowAtIndexPath_(self.table, self.index)
            self.interface.on_select.assert_not_called()
            check.return_value = (self.interface, self.interface.tree_actions)
            self.controller.tableView_didSelectRowAtIndexPath_(self.table, self.index)
            self.interface.on_select.assert_called_once_with()
            self.table.cellForRowAtIndexPath.return_value = None
            self.controller.tableView_didSelectRowAtIndexPath_(self.table, self.index)
            self.interface.on_select.assert_called_once()

    def test_source_retirement_scrubs_bound_tree_cells_even_when_window_is_detached(self):
        namespace = self.controller.tableView_cellForRowAtIndexPath_.__globals__
        impl = namespace['IOSFileList']()
        impl.interface = self.interface
        impl.interface.tree_actions = SimpleNamespace(end_drag=Mock())
        impl.native = SimpleNamespace(window=None)
        impl._tree_cells = {1: self.cell}
        self.cell.textLabel.text = 'Private filename'
        self.cell.detailTextLabel.text = 'Private path'
        self.cell.imageView.image = object()
        self.cell.accessibilityLabel = 'Private label'
        clear = Mock()
        with patch.dict('sys.modules', {'commonUtils.ui.native.recycled_tree_ios':
                                        SimpleNamespace(clear=clear)}):
            impl.prepare_source_change()
        self.assertEqual(self.cell.textLabel.text, '')
        self.assertEqual(self.cell.detailTextLabel.text, '')
        self.assertIsNone(self.cell.imageView.image)
        self.assertEqual(self.cell.accessibilityLabel, '')
        self.assertEqual(impl._tree_cells, {})
        clear.assert_called_once_with(self.cell)
        impl.interface.tree_actions.end_drag.assert_called_once_with()

    def test_rows_without_icons_clear_recycled_images_without_reserving_an_extra_icon_slot(self):
        self.row.icon = None
        self.interface.appearance.icon_size = 32
        self.cell.imageView.image = object()
        self.bind()
        self.assertIsNone(self.cell.imageView.image)
        self.assertEqual(self.cell.separatorInset, (0, 12, 0, 12))

    @unittest.skipUnless(importlib.util.find_spec('toga'), 'Optional Toga backend is not installed')
    def test_row_dropdown_resolves_current_row_and_rejects_retired_accessory(self):
        import asyncio
        from unittest.mock import AsyncMock
        namespace = self.controller.tableView_cellForRowAtIndexPath_.__globals__
        bind, clear = namespace['_bind_actions'], namespace['_clear_actions']
        interface = type('Interface', (), {})()
        interface.appearance = SimpleNamespace(apple_color=lambda role: role, title_lines=1, row_height=48)
        interface._primary_action = 'Actions'
        interface._impl = SimpleNamespace(primary_action_enabled=True)
        interface.enabled = True
        row = SimpleNamespace(index=0, title='Current.md')
        interface.data = [row]
        interface.menu_provider = AsyncMock(return_value=['native action'])
        button = Mock()
        cell = SimpleNamespace(accessoryView=button)
        classes = {name: Mock() for name in ('UIMenu', 'UIDeferredMenuElement')}
        completion = Mock()
        loop = asyncio.new_event_loop()
        self.addCleanup(loop.close)
        bridge = SimpleNamespace(objc_property=Mock(), SEL=Mock(), CGRect=Mock(), CGPoint=object,
            ObjCClass=lambda name: classes[name], Block=lambda callback, *args: callback,
            objc_id=object, ns_from_py=lambda value: value, send_super=Mock())
        with patch.dict('sys.modules', {'rubicon.objc': bridge}), \
                patch.dict(namespace, {'_row_action_type': Mock(),
                    'ObjCInstance': lambda value: SimpleNamespace(copy=lambda: value),
                    'ObjCBlock': lambda value, *args: value}), \
                patch('toga.App.app', SimpleNamespace(loop=loop)):
            bind(interface, cell, row)
            self.assertTrue(button.showsMenuAsPrimaryAction)
            provider = button.menu_provider_block
            provider(completion)
            loop.run_until_complete(asyncio.sleep(0))
            interface.menu_provider.assert_awaited_once_with(row)
            completion.assert_called_once_with(['native action'])
            clear(cell)
            provider(completion)
            loop.run_until_complete(asyncio.sleep(0))
            self.assertEqual(completion.call_args.args[0], [])
            interface.menu_provider.assert_awaited_once()
            self.assertIsNone(button.menu)

    def test_detached_cell_is_rebound_on_display_without_new_cell_request(self):
        self.bind()
        self.controller.tableView_didEndDisplayingCell_forRowAtIndexPath_(self.table, self.cell, self.index)
        self.assertEqual(self.cell.textLabel.text, '')
        self.assertIsNone(self.cell.imageView.image)
        # UIKit can retain the cell when the lock screen replaces the window
        # root, then display it again without cellForRowAtIndexPath.
        self.controller.tableView_willDisplayCell_forRowAtIndexPath_(self.table, self.cell, self.index)
        self.assertEqual(self.cell.textLabel.text, 'Documents')
        self.assertEqual(self.cell.detailTextLabel.text, 'Folder details')
        self.assertIs(self.cell.imageView.image, self.icon)
        self.assertEqual(self.cell.accessibilityLabel, 'Documents. Folder')
        self.assertEqual(self.cell.accessoryType, 1)
        self.table.dequeueReusableCellWithIdentifier.assert_called_once()
        self.table.reloadData.assert_not_called()

    def test_late_retirement_does_not_blank_a_cell_already_associated_with_a_row(self):
        self.bind()
        self.table.indexPathForCell.return_value = self.index
        self.controller.tableView_didEndDisplayingCell_forRowAtIndexPath_(self.table, self.cell, self.index)
        self.assertEqual(self.cell.textLabel.text, 'Documents')
        self.assertIs(self.cell.imageView.image, self.icon)
        self.assertEqual(self.cell.accessibilityLabel, 'Documents. Folder')

    def test_display_rebinds_current_source_and_cached_thumbnail(self):
        self.bind()
        new_icon = object()
        current = SimpleNamespace(title='New.md', subtitle='', folder=False, icon=self.row.icon)
        self.interface.data = [current]
        self.interface.row_visible.side_effect = lambda index: setattr(
            current, 'icon', SimpleNamespace(_impl=SimpleNamespace(native=new_icon)))
        self.controller.tableView_willDisplayCell_forRowAtIndexPath_(self.table, self.cell, self.index)
        self.assertEqual(self.cell.textLabel.text, 'New.md')
        self.assertEqual(self.cell.detailTextLabel.text, '')
        self.assertEqual(self.cell.accessoryType, 0)
        self.assertEqual(self.cell.accessibilityLabel, 'New.md. File')
        self.assertIs(self.cell.imageView.image, new_icon)
        self.assertEqual(self.cell.backgroundColor, 'surface')

    def test_reused_cells_keep_only_the_groups_outer_corners(self):
        self.interface.data = [self.row] * 3
        for index, corners in ((0, 3), (2, 12), (1, 0)):
            self.index.row = index
            self.bind()
            self.assertEqual(self.cell.layer.maskedCorners, corners)
            self.assertEqual(self.cell.layer.cornerRadius, 16)
        self.interface.data = [self.row]
        self.index.row = 0
        self.bind()
        self.assertEqual(self.cell.layer.maskedCorners, 15)

    def test_last_and_single_rows_keep_the_same_content_insets_as_other_rows(self):
        # UITableViewCell uses the leading separator inset for content layout;
        # a huge inset to hide the final separator pushes its title offscreen.
        for count in (3, 1):
            self.interface.data = [self.row] * count
            for index in reversed(range(count)):
                self.index.row = index
                self.bind()
                self.assertEqual(self.cell.separatorInset, (0, 12, 0, 12))
                self.assertEqual(self.cell.layoutMargins, (0, 12, 0, 12))
                self.assertFalse(self.cell.preservesSuperviewLayoutMargins)
                self.assertEqual(self.cell.textLabel.text, 'Documents')
                self.assertEqual(self.separator.isHidden(), index == count - 1)

    def test_separator_spans_the_cell_with_equal_insets_past_the_accessory(self):
        namespace = self.controller.tableView_cellForRowAtIndexPath_.__globals__
        cell = Mock()
        cell.viewWithTag.return_value = None
        line = Mock()
        with patch.dict(namespace, {'UIView': Mock()}):
            namespace['UIView'].alloc.return_value.init.return_value = line
            namespace['_bind_separator'](cell, last=False, color='border')
        cell.addSubview.assert_called_once_with(line)
        cell.contentView.addSubview.assert_not_called()
        line.leadingAnchor.constraintEqualToAnchor.assert_called_once_with(cell.leadingAnchor, constant=12)
        line.trailingAnchor.constraintEqualToAnchor.assert_called_once_with(cell.trailingAnchor, constant=-12)
        line.bottomAnchor.constraintEqualToAnchor.assert_called_once_with(cell.bottomAnchor)
        line.heightAnchor.constraintEqualToConstant.assert_called_once_with(1)

    def test_recycled_last_row_gets_its_separator_back_when_moved_to_middle(self):
        self.bind()
        self.assertTrue(self.separator.isHidden())
        self.interface.data = [self.row] * 3
        self.index.row = 1
        self.bind()
        self.assertFalse(self.separator.isHidden())


    def test_ios_thumbnail_changes_update_one_cell_and_reject_retired_rows(self):
        import ast
        import sys
        from unittest.mock import Mock
        path = Path(__file__).parents[2] / 'ui/native/recycled_list_ios.py'
        source = ast.parse(path.read_text())
        owner = next(node for node in source.body if isinstance(node, ast.ClassDef) and node.name == 'IOSFileList')
        method = next(node for node in owner.body if isinstance(node, ast.FunctionDef) and node.name == 'source_change')
        row_image = next(node for node in source.body if isinstance(node, ast.FunctionDef) and node.name == '_row_image')
        namespace = {}
        exec(compile(ast.Module(body=[row_image, method], type_ignores=[]), str(path), 'exec'), namespace)
        image = object()
        row = SimpleNamespace(index=0, icon=SimpleNamespace(_impl=SimpleNamespace(native=image)))
        cell = SimpleNamespace(imageView=SimpleNamespace(image=None), accessoryView=None, setNeedsLayout=Mock())
        native = Mock()
        native.cellForRowAtIndexPath.return_value = cell
        host = SimpleNamespace(interface=SimpleNamespace(data=[row]), native=native)
        libs = SimpleNamespace(NSIndexPath=SimpleNamespace(indexPathForRow=lambda *args, **kwargs: 0))
        with patch.dict(sys.modules, {'toga_iOS.libs': libs}):
            namespace['source_change'](host, item=row)
            self.assertIs(cell.imageView.image, image)
            native.reloadData.assert_not_called()
            unchecked, checked = object(), object()
            host.interface.selection_indicators = (unchecked, checked)
            host.interface.checked_indices = {0}
            namespace['source_change'](host, item=row)
            self.assertIs(cell.imageView.image, checked)
            host.interface.checked_indices.clear()
            namespace['source_change'](host, item=row)
            self.assertIs(cell.imageView.image, unchecked)
            native.reloadData.assert_not_called()
            native.reset_mock()
            host.interface.data = [object()]
            namespace['source_change'](host, item=row)
            native.cellForRowAtIndexPath.assert_not_called()


@unittest.skipUnless(importlib.util.find_spec('toga'), 'Optional Toga backend is not installed')
class IOSRowImageScaleTests(unittest.TestCase):
    def test_retina_pixels_keep_a_28_point_row_image_on_reload(self):
        from commonUtils.ui.native.recycled_list import thumbnail_image
        for scale in (2, 3):
            with self.subTest(scale=scale):
                backend = type('Image', (), {'__module__': 'toga_iOS.images'})()
                backend.native = Mock(size=SimpleNamespace(width=100, height=200))
                image = SimpleNamespace(_impl=backend)
                decoded = SimpleNamespace(_impl=SimpleNamespace(native=SimpleNamespace(
                    CGImage='pixels', size=SimpleNamespace(width=28 * scale, height=28 * scale))))
                renderer = Mock(format=SimpleNamespace(scale=scale))
                def render(draw):
                    draw(None)
                    return b'png'
                renderer.PNGDataWithActions.side_effect = render
                renderer_class = Mock()
                renderer_class.alloc.return_value.initWithSize.return_value = renderer
                uiimage = Mock()
                uiimage.imageWithCGImage.side_effect = lambda pixels, scale, orientation: SimpleNamespace(
                    size=SimpleNamespace(width=decoded._impl.native.size.width / scale,
                                         height=decoded._impl.native.size.height / scale))
                with patch.dict('sys.modules', {
                        'rubicon.objc': SimpleNamespace(Block=lambda draw, *args: draw, objc_id=object,
                            CGRect=lambda *values: values, ObjCClass=lambda name: uiimage),
                        'toga_iOS.libs': SimpleNamespace(UIGraphicsImageRenderer=renderer_class,
                            CGSize=lambda *values: values),
                        'toga_iOS.images': SimpleNamespace(nsdata_to_bytes=lambda data: data)}), \
                        patch('toga.Image', return_value=decoded):
                    result = thumbnail_image(image)
                self.assertEqual(result._impl.native.size.width, 28)
                self.assertEqual(result._impl.native.size.height, 28)
                backend.native.drawInRect.assert_called_once()
                origin, size = backend.native.drawInRect.call_args.args[0]
                for actual, expected in zip((*origin, *size), (7, 0, 14, 28)):
                    self.assertAlmostEqual(actual, expected)
