"""Shared host/join choices, discovery rows, cancellable connections, invite cards and results."""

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
import asyncio
from importlib.util import find_spec
import unittest

HAS_TOGA = find_spec('toga') is not None and find_spec('toga_dummy') is not None
HAS_SEGNO = find_spec('segno') is not None
if HAS_TOGA:
    import toga
    from commonUtils.integrations.rooms.discovery import FoundRoom
    from commonUtils.ui.native.rooms.connection import ConnectionAttempt, Outcome, scan_invite
    from commonUtils.ui.native.rooms.invite_card import InviteCode, invite_card
    from commonUtils.ui.native.rooms.results import Celebration, ranked, result_title
    from commonUtils.ui.native.rooms.screens import (RoomStrings, RoomTheme, choice_widgets, connecting_view,
                                                     fill_rows, found_entries, nearby_entries)
    from commonUtils.ui.native.sharing import clipboard_text, copy_text


def texts(widget):
    found = []
    for child in [widget, *getattr(widget, 'children', [])]:
        if child is not widget and getattr(child, 'children', None):
            found.extend(texts(child))
        elif isinstance(child, (toga.Button, toga.Label)):
            found.append(child.text)
    return found


@unittest.skipUnless(HAS_TOGA, 'Room screens require Toga with the dummy backend')
class RoomScreenTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = toga.App('Rooms', 'org.example.rooms')

    def test_choices_follow_the_shared_order_and_app_wording(self):
        strings = RoomStrings(room='lobby', rooms='lobbies')
        self.assertEqual([choice.key for choice in strings.host_choices(nearby=True, online=True)],
                         ['wifi', 'nearby', 'online'])
        self.assertEqual([choice.key for choice in strings.host_choices()], ['wifi'])
        join = strings.join_choices(scan=True, nearby=True)
        self.assertEqual([choice.key for choice in join], ['scan', 'paste', 'wifi', 'nearby'])
        self.assertEqual(join[2].description, 'Find lobbies on the same Wi-Fi network or hotspot.')
        custom = strings.with_values(paste='Paste Invite Link', paste_description='')
        self.assertEqual(custom.join_choices(scan=False)[0], type(join[0])('paste', 'Paste Invite Link'))

    def test_choice_widgets_use_the_app_theme(self):
        made = []

        def button(text, handler, role):
            made.append((text, role))
            return toga.Button(text, on_press=handler)

        theme = RoomTheme(button=button)
        pressed = []
        handlers = {key: (lambda widget, key=key: pressed.append(key))
                    for key in ('scan', 'paste', 'wifi', 'nearby')}
        widgets = choice_widgets(theme, RoomStrings().join_choices(nearby=True), handlers)
        self.assertEqual(made, [('Scan QR code', 'primary'), ('Paste invite', 'choice'), ('Local Wi-Fi', 'choice'),
                                ('Google Nearby', 'choice')])
        self.assertIsInstance(widgets[0], toga.Button)
        widgets[0].on_press()
        self.assertEqual(pressed, ['scan'])
        self.assertIn('Use a shared invite, including for online play.', texts(widgets[1]))

    def test_discovery_rows_sort_select_and_caption(self):
        found = {'b': FoundRoom.checked('beta', '192.168.1.9', 1, {'pw': '1'}),
                 'a': FoundRoom.checked('Alpha', '192.168.1.8', 1)}
        rows = toga.Box()
        chosen = []
        fill_rows(RoomTheme(), rows, found_entries(found), lambda widget, value: chosen.append(value),
                  detail=lambda room: 'Password required' if room.attribute('pw') == '1' else '')
        self.assertEqual(texts(rows), ['Alpha', 'beta', 'Password required'])
        rows.children[0].on_press()
        self.assertEqual(chosen, [found['a']])
        self.assertEqual(nearby_entries({'x': ('room2', 'Zed'), 'y': ('room1', 'amy')}),
                         [('amy', ('room1', 'amy')), ('Zed', ('room2', 'Zed'))])

    def test_connecting_view_surface_and_cancel(self):
        surfaces = []
        theme = RoomTheme(surface=lambda view: surfaces.append(view) or toga.Box(children=[view]))
        view, bar = connecting_view(theme, 'Joining lobby', lambda widget: None)
        self.assertEqual(texts(view), ['Joining lobby', 'Cancel'])
        self.assertTrue(bar.is_running)
        plain, none = connecting_view(RoomTheme(), 'Opening', progress=False)
        self.assertIsNone(none)
        self.assertEqual(texts(plain), ['Opening'])
        self.assertEqual(len(surfaces), 1)

    def test_results_order_titles_and_celebration_off_device(self):
        self.assertEqual(ranked({'p2': 3, 'p1': 3, 'p3': 9}, winners=('p2',)), [('p3', 9), ('p2', 3), ('p1', 3)])
        self.assertEqual(result_title(['a']), 'Winner')
        self.assertEqual(result_title(['a', 'b']), 'Shared first place')
        self.assertEqual(result_title(['a', 'b'], head_to_head=True), 'Tied match')
        celebration = Celebration(self.app)
        self.assertIsNone(celebration.show())
        celebration.dismiss()

    def test_host_clipboard_round_trip(self):
        copy_text(self.app, 'demo://join/192.168.1.4:4242')
        self.assertEqual(clipboard_text(self.app), 'demo://join/192.168.1.4:4242')

    @unittest.skipUnless(HAS_SEGNO, 'Invite QR codes need segno')
    def test_invite_code_is_rendered_once_per_link(self):
        rendered = []

        def render(link, style):
            rendered.append(link)
            from commonUtils.integrations.rooms.qr import qr_png
            return qr_png(link, style)

        code = InviteCode(render=render)
        first = code.view('demo://join/192.168.1.4:4242', size=96, alt_text='Lobby QR code')
        again = code.image_for('demo://join/192.168.1.4:4242')
        self.assertIs(first.image, again)
        code.image_for('demo://join/192.168.1.5:4242')
        self.assertEqual(len(rendered), 2)
        self.assertEqual((first.style.width, first.alt_text), (96, 'Lobby QR code'))
        card = invite_card(RoomTheme(), [toga.Label('Private Wi-Fi lobby')], first)
        self.assertEqual(card.children[1], first)
        self.assertEqual(card.children[0].style.flex, 1)


@unittest.skipUnless(HAS_TOGA, 'Room connections require Toga with the dummy backend')
class ConnectionAttemptTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.shown, self.restored = [], []

        def present(view):
            self.shown.append(view)
            return self.restored.append

        self.attempt = ConnectionAttempt(RoomTheme(), present, errors=(ValueError,))

    async def test_success_error_and_busy(self):
        started = asyncio.Event()
        release = asyncio.Event()

        async def operation():
            started.set()
            await release.wait()

        running = asyncio.create_task(self.attempt.run('Joining', operation,
                                                       succeeded=lambda: self.restored.append('room')))
        await started.wait()
        self.assertIsNone(await self.attempt.run('Again', operation), 'one attempt at a time')
        release.set()
        self.assertEqual(await running, Outcome(succeeded=True))

        async def failing():
            raise ValueError('The host ended the lobby.')

        outcome = await self.attempt.run('Joining', failing)
        self.assertEqual(str(outcome.error), 'The host ended the lobby.')
        self.assertEqual(self.restored, ['room', True, False], 'the room is shown before the progress view goes')
        self.assertFalse(self.attempt.busy)

        async def unexpected():
            raise KeyError('bug')

        with self.assertRaises(KeyError):
            await self.attempt.run('Joining', unexpected)

    async def test_cancel_button_cancels_only_the_operation(self):
        async def forever():
            await asyncio.Event().wait()

        running = asyncio.create_task(self.attempt.run('Pairing nearby', forever, cancellable=True))
        await asyncio.sleep(0)
        await asyncio.sleep(0)
        cancel = [child for child in self.shown[0].children if isinstance(child, toga.Button)][0]
        cancel.on_press()
        self.assertEqual(await running, Outcome(cancelled=True))
        self.assertEqual(self.restored, [False])

    async def test_scan_invite_parses_or_reports_camera_access(self):
        class Viewfinder:
            def __init__(self, allowed, code):
                self.allowed, self.code = allowed, code

            async def permission(self):
                return self.allowed

            async def scan(self, prompt):
                return self.code

        self.assertEqual(await scan_invite(Viewfinder(True, 'demo://x'), 'Scan', str.upper), 'DEMO://X')
        self.assertIsNone(await scan_invite(Viewfinder(True, None), 'Scan', str.upper))
        self.assertIsNone(await scan_invite(Viewfinder(True, 'x'), 'Scan', str.upper, current=lambda: False))
        with self.assertRaisesRegex(ValueError, 'Camera access'):
            await scan_invite(Viewfinder(False, 'x'), 'Scan', str.upper)
        with self.assertRaisesRegex(ValueError, 'Camera access'):
            await scan_invite(None, 'Scan', str.upper)


if __name__ == '__main__':
    unittest.main()
