"""Browser and URI launch results and cross-platform process probes."""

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
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from commonUtils.integrations import applications
from commonUtils.integrations.web import open_url
from commonUtils.runtime.platform import OS


class OpenUrlTests(unittest.TestCase):
    def test_open_url_reports_whether_a_browser_accepted_the_link(self):
        with patch('commonUtils.integrations.web.webbrowser.open', return_value=True) as browser:
            self.assertTrue(open_url('https://example.com'))
        browser.assert_called_once_with('https://example.com')
        with patch('commonUtils.integrations.web.webbrowser.open', return_value=False):
            self.assertFalse(open_url('https://example.com'))


class ProcessProbeTests(unittest.TestCase):
    def test_windows_matches_image_name_case_insensitively(self):
        result = subprocess.CompletedProcess([], 0, stdout='"OBSIDIAN.EXE","42"\n')
        with patch.object(applications, 'get_os', return_value=OS.WIN), \
                patch.object(applications.subprocess, 'run', return_value=result) as run:
            self.assertTrue(applications.is_process_running('Obsidian'))
        self.assertIn('IMAGENAME eq Obsidian.exe', run.call_args.args[0])

    def test_macos_uses_exact_process_name_and_reports_probe_failure_as_not_running(self):
        with patch.object(applications, 'get_os', return_value=OS.MAC), \
                patch.object(applications.subprocess, 'run',
                             return_value=subprocess.CompletedProcess([], 1)) as run:
            self.assertFalse(applications.is_process_running('Obsidian'))
        self.assertEqual(run.call_args.args[0], ['pgrep', '-x', 'Obsidian'])
        with patch.object(applications, 'get_os', return_value=OS.MAC), \
                patch.object(applications.subprocess, 'run', side_effect=OSError):
            self.assertFalse(applications.is_process_running('Obsidian'))

    def test_linux_matches_command_name_or_command_line_marker(self):
        with tempfile.TemporaryDirectory() as folder:
            proc = Path(folder)
            (proc / 'self').mkdir()
            sandboxed = proc / '17'
            sandboxed.mkdir()
            (sandboxed / 'comm').write_text('bwrap\n')
            (sandboxed / 'cmdline').write_bytes(b'bwrap\x00--app\x00md.obsidian.Obsidian\x00')
            with patch.object(applications, 'Path', side_effect=lambda value: proc if value == '/proc' else Path(value)):
                self.assertFalse(applications._linux_process_running('obsidian', ()))
                self.assertTrue(applications._linux_process_running('obsidian', ('md.obsidian.obsidian',)))
                self.assertTrue(applications._linux_process_running('bwrap', ()))


if __name__ == '__main__':
    unittest.main()
