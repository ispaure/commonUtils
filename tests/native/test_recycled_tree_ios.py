"""UIKit tree callbacks reject replaced sources and foreign drag sessions."""

# ----------------------------------------------------------------------------------------------------------------------
# AUTHORSHIP INFORMATION - THIS FILE BELONGS TO MARC-ANDRE VOYER HELPER FUNCTIONS CODEBASE

__author__ = 'Marc-André Voyer'
__copyright__ = 'Copyright (C) 2020-2026, Marc-André Voyer'
__license__ = "MIT License"
__maintainer__ = 'Marc-André Voyer'
__email__ = 'marcandre.voyer@gmail.com'
__status__ = 'Production'

# ----------------------------------------------------------------------------------------------------------------------

import importlib.util
from pathlib import Path
from types import SimpleNamespace as NS
import unittest
from unittest.mock import Mock, patch
import weakref

from commonUtils.testing.stages import TestStage

TEST_STAGE = TestStage.REGRESSION


class Native:
    def __init_subclass__(cls, **kwargs):
        pass


class Interface:
    pass


class IOSTreeTests(unittest.TestCase):
    def setUp(self):
        self.classes = {name: Mock() for name in ('NSItemProvider', 'UIDragItem', 'UIDropProposal')}
        bridge = NS(ObjCClass=lambda name: self.classes.get(name, Native), ObjCProtocol=lambda name: object,
                    objc_method=lambda method: method, objc_property=lambda kind: None,
                    ns_from_py=lambda value: value, SEL=lambda value: value, CGRect=lambda *args: args)
        with patch.dict('sys.modules', {'rubicon.objc': bridge, 'rubicon.objc.types': NS(NSInteger=int)}):
            spec = importlib.util.spec_from_file_location('_ios_tree_test',
                Path(__file__).parents[2] / 'ui/native/recycled_tree_ios.py')
            self.module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(self.module)
        self.interface = Interface()
        self.row = NS(index=0, folder=True, tree_depth=2, tree_expanded=False)
        self.actions = NS(current=Mock(return_value=True), toggle=Mock(), start_drag=Mock(return_value=True),
                          can_drop=Mock(return_value=True), drop=Mock(), end_drag=Mock(), drag_token='opaque-token')
        self.interface.data = [self.row]
        self.interface.enabled, self.interface.updating = True, False
        self.interface.tree_actions = self.actions
        self.interface.appearance = NS(apple_color=lambda name: name, icon_size=20, title_lines=1)
        self.owner = weakref.ref(self.interface)

    def test_disclosure_rejects_disabled_updating_replaced_and_inactive_rows(self):
        button = self.module.TreeDisclosure()
        button.owner, button.row = self.owner, self.row
        button.toggle_(button)
        self.actions.toggle.assert_called_once_with(self.row)
        for change, restore in ((lambda: setattr(self.interface, 'enabled', False),
                                 lambda: setattr(self.interface, 'enabled', True)),
                                (lambda: setattr(self.interface, 'updating', True),
                                 lambda: setattr(self.interface, 'updating', False)),
                                (lambda: setattr(self.interface, 'data', [object()]),
                                 lambda: setattr(self.interface, 'data', [self.row])),
                                (lambda: setattr(self.actions.current, 'return_value', False),
                                 lambda: setattr(self.actions.current, 'return_value', True))):
            change()
            button.toggle_(button)
            self.actions.toggle.assert_called_once()
            restore()

    def test_delegate_identity_is_ready_before_native_initialization_or_attachment(self):
        class Delegate:
            @classmethod
            def alloc(cls):
                return cls()

            def init(self):
                self.initial = self.owner(), self.row, self.cell
                return self

        cell = object()
        delegate = self.module._new_delegate(Delegate, self.interface, self.row, cell=cell)
        self.assertEqual(delegate.initial, (self.interface, self.row, cell))

    def test_drag_payload_is_opaque_and_restricted_to_the_application(self):
        delegate = self.module.TreeDrag()
        delegate.owner, delegate.row = self.owner, self.row
        session = NS()
        items = delegate.dragInteraction_itemsForBeginningSession_(None, session)
        self.actions.start_drag.assert_called_once_with(self.row)
        self.classes['NSItemProvider'].alloc().initWithObject.assert_called_once_with('opaque-token')
        self.assertEqual(session.localContext, 'opaque-token')
        self.assertEqual(len(items), 1)
        self.assertTrue(delegate.dragInteraction_sessionIsRestrictedToDraggingApplication_(None, session))
        self.actions.start_drag.return_value = False
        self.assertEqual(delegate.dragInteraction_itemsForBeginningSession_(None, session), [])

    def test_native_receiver_exposes_only_properties_during_external_drag(self):
        # A bridged instance has no Python-only helper methods.
        receiver = NS(owner=self.owner, row=self.row, cell=NS())
        session = NS(localDragSession=None)
        drop = self.module.TreeDrop
        self.assertFalse(drop.dropInteraction_canHandleSession_(receiver, None, session))
        proposal = drop.dropInteraction_sessionDidUpdate_(receiver, None, session)
        factory = self.classes['UIDropProposal'].alloc().initWithDropOperation
        factory.assert_called_once_with(1)
        self.assertIs(proposal, factory.return_value)
        drop.dropInteraction_performDrop_(receiver, None, session)
        drop.dropInteraction_sessionDidExit_(receiver, None, session)
        drop.dropInteraction_sessionDidEnd_(receiver, None, session)
        self.actions.drop.assert_not_called()
        self.assertEqual(receiver.cell.backgroundColor, 'surface')

    def test_drop_rechecks_identity_local_session_token_and_controller_authorization(self):
        delegate = self.module.TreeDrop()
        delegate.owner, delegate.row, delegate.cell = self.owner, self.row, NS()
        session = NS(localDragSession=NS(localContext='opaque-token'))
        self.assertTrue(delegate.dropInteraction_canHandleSession_(None, session))
        delegate.dropInteraction_sessionDidUpdate_(None, session)
        self.classes['UIDropProposal'].alloc().initWithDropOperation.assert_called_with(3)
        self.assertEqual(delegate.cell.backgroundColor, 'hover')
        delegate.dropInteraction_performDrop_(None, session)
        self.actions.drop.assert_called_once_with(self.row)
        for invalid in (NS(localDragSession=None), NS(localDragSession=NS(localContext='other-library'))):
            self.assertFalse(delegate.dropInteraction_canHandleSession_(None, invalid))
            delegate.dropInteraction_performDrop_(None, invalid)
            self.actions.drop.assert_called_once()
        self.interface.data = [object()]
        self.assertFalse(delegate.dropInteraction_canHandleSession_(None, session))

    def test_retirement_removes_private_row_references_and_late_disclosure_callbacks(self):
        button = self.module.TreeDisclosure()
        button.owner, button.row, button.setHidden = self.owner, self.row, Mock()
        drag, drop = self.module.TreeDrag(), self.module.TreeDrop()
        drag.owner = drop.owner = self.owner
        drag.row = drop.row = self.row
        cell = NS(tree_owner=self.owner, tree_row=self.row, tree_disclosure=button,
                  tree_drag=(None, drag), tree_drop=(None, drop), textLabel=NS(attributedText='Private'))
        drop.cell = cell
        self.module.clear(cell)
        self.assertIsNone(cell.tree_row)
        self.assertIsNone(cell.textLabel.attributedText)
        self.assertIsNone(drop.cell)
        button.toggle_(button)
        self.actions.toggle.assert_not_called()

    def test_recycled_tree_applies_native_title_size_before_underlining(self):
        self.interface.appearance.body_text = 15
        self.interface._tree_icons = {'landing': None}
        self.row.tree_expanded = None
        self.row.tree_landing = True
        self.row.title = 'Projects'
        self.classes['NSAttributedString'] = attributed = Mock()
        old_font = Mock()
        old_font.fontWithSize.return_value = 'native-15pt'
        cell = NS(tree_disclosure=None, tree_drag=(None, NS()), tree_drop=(None, NS()),
                  textLabel=NS(font=old_font, textColor='text'), imageView=NS())
        with patch.object(self.module, 'layout'):
            self.module.bind(self.interface, cell, self.row)
        old_font.fontWithSize.assert_called_once_with(15)
        self.assertEqual(cell.textLabel.font, 'native-15pt')
        attributed.alloc().initWithString.assert_called_once_with('Projects',
            attributes={'NSUnderline': 1, 'NSFont': 'native-15pt', 'NSColor': 'text'})

    def test_layout_reserves_disclosure_and_action_width_without_overlapping_names(self):
        def rect(x, y, width, height):
            return NS(origin=NS(x=x, y=y), size=NS(width=width, height=height))
        cell = NS(tree_owner=self.owner, tree_row=self.row, bounds=rect(0, 0, 320, 48),
                  imageView=NS(), tree_disclosure=NS(), contentView=NS(bounds=rect(0, 0, 264, 48)),
                  textLabel=NS(frame=rect(0, 0, 200, 48)), detailTextLabel=NS(frame=rect(0, 28, 200, 16)))
        self.module.layout(cell)
        self.assertEqual(cell.tree_disclosure.frame, ((60, 0), (44, 48.0)))
        self.assertEqual(cell.textLabel.frame, ((104, 0), (156.0, 48)))
