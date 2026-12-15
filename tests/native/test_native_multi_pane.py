"""Two-pane geometry and the sidebar hand-off before a Back animation."""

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
import os
os.environ.setdefault('TOGA_BACKEND', 'toga_dummy')
from types import SimpleNamespace
import unittest
from importlib.util import find_spec
from unittest.mock import patch

from commonUtils.ui.native.multi_pane import MultiPaneGeometry

HAS_TOGA = find_spec('toga') is not None
if HAS_TOGA:
    import toga
    from toga.style import Pack
    from commonUtils.ui.native.multi_pane import PersistentSidebar


class GeometryTests(unittest.TestCase):
    def test_narrow_windows_show_one_pane(self):
        geometry = MultiPaneGeometry.measure(390, 800)
        self.assertFalse(geometry.wide)
        self.assertEqual(geometry.detail_width, 390)
        self.assertEqual(geometry.menu_width, 390)

    def test_wide_windows_clamp_the_sidebar(self):
        geometry = MultiPaneGeometry.measure(1200, 800)
        self.assertTrue(geometry.wide)
        self.assertEqual(geometry.sidebar_width, 320)
        self.assertEqual(geometry.detail_width, 880)
        self.assertEqual(MultiPaneGeometry.measure(700, 800).sidebar_width, 240)
        self.assertEqual(geometry.direction, 'row')

    def test_vertical_fold_sets_the_sidebar_edge_and_gap(self):
        fold = SimpleNamespace(x=300, y=0, width=20, height=800, vertical=True)
        geometry = MultiPaneGeometry.measure(620, 800, fold)
        self.assertTrue(geometry.wide)
        self.assertEqual((geometry.sidebar_width, geometry.gap_x, geometry.detail_width), (300, 20, 300))
        narrow = SimpleNamespace(x=200, y=0, width=20, height=800, vertical=True)
        self.assertFalse(MultiPaneGeometry.measure(420, 800, narrow).wide)

    def test_horizontal_fold_stacks_the_panes(self):
        fold = SimpleNamespace(x=0, y=400, width=600, height=30, vertical=False)
        geometry = MultiPaneGeometry.measure(600, 900, fold)
        self.assertTrue(geometry.stacked)
        self.assertEqual((geometry.sidebar_height, geometry.gap_y, geometry.detail_height), (400, 30, 470))
        self.assertEqual(geometry.detail_width, 600)
        self.assertEqual(geometry.direction, 'column')


@unittest.skipUnless(HAS_TOGA, 'Sidebar hand-off tests require Toga')
class PersistentSidebarTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = toga.App('Panes', 'org.example.panes')

    def make(self, **kwargs):
        sidebar = toga.Box(style=Pack(width=320))
        root = toga.Box(children=[sidebar, toga.Box(style=Pack(flex=1))], style=Pack(direction='row'))
        return sidebar, root, PersistentSidebar(sidebar, root, **kwargs)

    def test_mount_moves_the_sidebar_and_arranges_the_page(self):
        sidebar, root, panes = self.make()
        geometry = MultiPaneGeometry.measure(1200, 800)
        page = toga.Box(children=[toga.Box()], style=Pack(direction='column'))
        self.assertTrue(panes.mount(page, geometry))
        self.assertIs(page.children[0], sidebar)
        self.assertEqual(page.style.direction, 'row')
        self.assertFalse(panes.mount(page))
        panes.mount(root)
        self.assertIs(root.children[0], sidebar)
        self.assertEqual(page.style.direction, 'column', 'a page without the sidebar stacks its own content')

    def test_prepare_return_lays_out_the_revealed_page_before_the_slide(self):
        fitted = []
        sidebar, root, panes = self.make(fit=lambda panel, geometry: fitted.append((panel, geometry.detail_width)))
        geometry = MultiPaneGeometry.measure(1200, 800)
        revealed = toga.Box(children=[toga.Box()], style=Pack(direction='column'))
        outgoing = toga.Box(children=[toga.Box()], style=Pack(direction='column'))
        panes.mount(revealed, geometry)
        panes.mount(outgoing)
        order = []
        with patch('commonUtils.ui.native.multi_pane.layout_now', side_effect=lambda panel: order.append(
                ('layout', panel, sidebar.parent is panel, panel.style.direction))):
            self.assertTrue(panes.prepare_return(revealed, outgoing_size=(320, 800)))
        self.assertEqual(order, [('layout', revealed, True, 'row')])
        self.assertEqual(fitted, [(revealed, 880)])
        holder = outgoing.children[0]
        self.assertEqual((holder.style.width, outgoing.style.direction), (320, 'row'),
                         'the outgoing page keeps its layout while it slides away')
        self.assertTrue(panes.finish_return())
        self.assertNotIn(holder, outgoing.children)
        self.assertFalse(panes.finish_return())
        self.assertFalse(panes.prepare_return(revealed), 'nothing moves when the sidebar is already there')

    def test_a_layout_pass_during_the_slide_keeps_the_sidebar_in_the_revealed_page(self):
        sidebar, root, panes = self.make()
        geometry = MultiPaneGeometry.measure(1200, 800)
        outgoing = toga.Box(children=[toga.Box()], style=Pack(direction='column'))
        panes.mount(outgoing, geometry)
        with patch('commonUtils.ui.native.multi_pane.layout_now'):
            self.assertTrue(panes.prepare_return(root, outgoing_size=(320, 800)))
        self.assertIs(panes.returning, root)
        # Routes still list the outgoing page on top until the slide ends.
        narrower = MultiPaneGeometry.measure(1000, 800)
        self.assertFalse(panes.mount(outgoing, narrower))
        self.assertIs(sidebar.parent, root, 'the revealed page keeps the sidebar while it slides in')
        self.assertIs(panes.geometry, narrower)
        self.assertTrue(panes.finish_return())
        self.assertIsNone(panes.returning)
        self.assertTrue(panes.mount(outgoing), 'after the slide the sidebar follows the page on top again')

    def test_layout_now_applies_frames_before_sizing_scroll_content(self):
        from commonUtils.ui.native import multi_pane
        content = toga.Box(children=[toga.Box()])
        page = toga.Box(children=[toga.ScrollContainer(content=content)])
        order = []
        with patch.object(toga.Box, 'refresh', autospec=True, side_effect=lambda box: order.append(('refresh', box))), \
                patch.object(multi_pane, '_apply_native_layout', side_effect=lambda widget: order.append(('native', widget))):
            multi_pane.layout_now(page)
        self.assertEqual(order, [('refresh', page), ('native', page), ('refresh', content), ('native', page)],
                         'scroll content is sized from the scroll view width the page just received')

    def test_layout_now_lays_out_scroll_content_without_waiting(self):
        from commonUtils.ui.native.multi_pane import layout_now
        content = toga.Box(children=[toga.Box()])
        scroll = toga.ScrollContainer(content=content)
        page = toga.Box(children=[scroll])
        with patch.object(toga.Box, 'refresh', autospec=True) as refresh:
            layout_now(page)
        self.assertEqual([call.args[0] for call in refresh.call_args_list], [page, content])


if __name__ == '__main__':
    unittest.main()
