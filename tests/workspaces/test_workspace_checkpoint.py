"""Portable workspace schema, privacy and restore admission."""

from copy import deepcopy
import json
from uuid import uuid4

from commonUtils.testing.stages import TestStage
from commonUtils.tests.qt_test_case import QtTestCase
from commonUtils.ui import pyside as qt
from commonUtils.ui.workspaces.workspace import Workspace
from commonUtils.ui.workspaces.workspace_checkpoint import capture, fit_frame, restore
from commonUtils.ui.workspaces.workspace_policy import WorkspacePolicy

TEST_STAGE = TestStage.REGRESSION


class CheckpointTests(QtTestCase):
    def setUp(self):
        self.app = qt.QApplication.instance() or qt.QApplication([])

    def host(self):
        host = Workspace(lambda title: qt.QLabel(title), policy=WorkspacePolicy())
        host.resize(900, 540)
        host.show()
        self.addCleanup(host.close)
        return host

    def test_admission_excludes_private_view_and_preserves_missing_resource_identity(self):
        host = self.host()
        secret = host.add_view('decrypted/notes/secret.md')
        secret.setProperty('workspace_tab_tooltip', 'password=private')
        ordinary = host.add_view('public filename')
        peer = host.add_view('other file')
        resource = uuid4().hex
        ids = {ordinary: (uuid4().hex, resource), peer: (uuid4().hex, resource)}
        secret_window = host.detach_dock(host.docks[0])
        self.addCleanup(secret_window.close)
        snapshot = capture(host, ids.get)
        encoded = json.dumps(snapshot)
        for value in ('decrypted', 'secret', 'password', 'public filename', 'other file'):
            self.assertNotIn(value, encoded)
        self.assertEqual(len(snapshot['windows']), 1)
        restored = self.host()
        def admit(owner, key, identity):
            self.assertEqual(identity, resource)
            if key == ids[peer][0]:
                return None
            owner.add_view('admitted')
            return owner.docks[-1]
        self.assertEqual(restore(restored, snapshot, admit), {ids[peer][0]})
        self.assertEqual(len(restored.docks), 1)

    def test_invalid_topology_rejected_before_callbacks(self):
        host = self.host()
        key = uuid4().hex
        host.add_view('example')
        original = capture(host, lambda _: (key, key))
        restored = self.host()
        for change in ('duplicate', 'unsupported', 'unknown', 'path', 'dangling'):
            data = deepcopy(original)
            group = data['windows'][0]['tree']
            if change == 'duplicate':
                group['tabs'] *= 2
            elif change == 'unsupported':
                data['version'] = 9
            elif change == 'unknown':
                group['private_path'] = 'secret'
            elif change == 'path':
                group['tabs'][0]['resource'] = '/home/name/file'
            else:
                group['active'] = uuid4().hex
            with self.subTest(change=change), self.assertRaises(ValueError):
                restore(restored, data, lambda *_: self.fail('Opened before full validation'))
            self.assertFalse(restored.all_docks)

    def test_replaced_display_and_rotated_work_area(self):
        placement = dict(available=[-1920, 80, 1920, 1080], frame=[-2200, 900, 1700, 400], dpi=192)
        screen = qt.QRect(50, 32, 800, 1100)
        rect = fit_frame(placement, screen)
        self.assertTrue(screen.contains(rect))
        self.assertEqual(rect.x(), screen.x())
        self.assertEqual(rect.bottom(), screen.bottom())
        self.assertAlmostEqual(rect.width() / screen.width(), 1700 / 1920, places=2)
