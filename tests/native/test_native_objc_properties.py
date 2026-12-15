"""UIKit property setters that do not depend on Rubicon's property lookup."""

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
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from commonUtils.ui.native.objc_properties import hide_scroll_edge_effects, is_hidden, set_hidden, set_native


class RubiconView:
    """A UIView as Rubicon sees it on iOS: `view.hidden = x` only sets a Python attribute."""

    def __init__(self):
        self.native = dict(hidden=False, opaque=True)

    def setHidden_(self, value):
        self.native['hidden'] = bool(value)

    def isHidden(self):
        return self.native['hidden']

    def setOpaque_(self, value):
        self.native['opaque'] = bool(value)


class ObjCPropertyTests(unittest.TestCase):
    def test_setters_reach_the_native_object_where_assignment_would_not(self):
        view = RubiconView()
        view.hidden = True
        self.assertFalse(is_hidden(view), 'the fake ignores plain assignment, like Rubicon')
        self.assertIs(set_hidden(view), view)
        self.assertTrue(is_hidden(view))
        set_hidden(view, 0)
        self.assertFalse(is_hidden(view))
        set_native(view, 'opaque', False)
        self.assertEqual(view.native, dict(hidden=False, opaque=False))

    def test_scroll_edge_effects_are_hidden_where_uikit_has_them(self):
        top, bottom = RubiconView(), RubiconView()
        modern = SimpleNamespace(topEdgeEffect=top, bottomEdgeEffect=bottom, respondsToSelector=lambda name: True)
        older = SimpleNamespace(respondsToSelector=lambda name: False)
        with patch.dict('sys.modules', {'rubicon.objc': SimpleNamespace(SEL=str)}):
            self.assertIs(hide_scroll_edge_effects(modern), modern)
            hide_scroll_edge_effects(older)
        self.assertEqual((is_hidden(top), is_hidden(bottom)), (True, True))

    def test_an_object_without_the_setter_fails_loudly(self):
        with self.assertRaises(AttributeError):
            set_hidden(object())


if __name__ == '__main__':
    unittest.main()
