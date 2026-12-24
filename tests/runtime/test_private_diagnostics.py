"""Private values never reach a diagnostic sink: diagnostics, logging, tracebacks or standard streams."""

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
import io
import logging
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from commonUtils.runtime.diagnostics import DebugException, DebugLogger, LoggingOptions, Private, Severity, reveal
from commonUtils.runtime.diagnostics import privacy


CANARY = 'Zebra Canary Ledger'
FOLDER = 'Quokka Vault'


class PrivateDiagnosticsTests(unittest.TestCase):
    def setUp(self):
        self.values = privacy.private_values
        self.values.clear()
        self.addCleanup(self.values.clear)

    def test_a_marked_value_formats_only_as_a_placeholder(self):
        value = Private(CANARY)
        for text in (str(value), repr(value), f'{value}', f'{value:>40}', '%s' % value, '%r' % (value,), str([value])):
            self.assertNotIn(CANARY, text)
        self.assertEqual(str(Private(CANARY, 'item-3')), '[private:item-3]')
        self.assertEqual(reveal(value), CANARY)
        self.assertEqual(reveal(Private(value)), CANARY)

    def test_registered_values_and_paths_are_scrubbed_in_every_spelling(self):
        self.values.add_path(f'/cache/root/{FOLDER}/{CANARY}.pdf', root='/cache/root')
        for text in (f'opened /cache/root/{FOLDER}/{CANARY}.pdf', f'title {CANARY}', f'in {FOLDER!r}',
                     f'file:///cache/root/Quokka%20Vault/{CANARY.replace(" ", "%20")}.pdf',
                     f'{CANARY}.pdf', "C:\\\\cache\\\\Quokka Vault"):
            scrubbed = privacy.scrub(text)
            self.assertNotIn(CANARY, scrubbed); self.assertNotIn(FOLDER, scrubbed)
            self.assertNotIn('Quokka%20Vault', scrubbed)
        # Parts of the root itself stay readable.
        self.assertEqual(privacy.scrub('the /cache/root folder'), 'the /cache/root folder')
        self.assertEqual(privacy.scrub('ab'), 'ab')

    def test_a_prefix_hides_everything_after_it_and_short_values_are_ignored(self):
        self.values.add('xy', prefixes=['vault-remote:'])
        self.assertEqual(privacy.scrub(f"copy vault-remote:{FOLDER}/{CANARY}.mkv to local"), 'copy [private]')
        self.assertEqual(privacy.scrub("'vault-remote:a b' kept"), "'[private]' kept")
        self.assertEqual(privacy.scrub('xy stays'), 'xy stays')

    def test_scopes_and_forget_are_counted(self):
        self.values.add(CANARY)
        with self.values.scope(CANARY):
            self.assertNotIn(CANARY, privacy.scrub(CANARY))
        self.assertNotIn(CANARY, privacy.scrub(CANARY))
        self.values.forget(CANARY)
        self.assertEqual(privacy.scrub(CANARY), CANARY)
        self.assertFalse(self.values)

    def test_diagnostics_scrub_every_sink_the_file_and_the_critical_exception(self):
        self.values.add_path(f'{FOLDER}/{CANARY}.epub')
        events, dialogs = [], []
        with TemporaryDirectory() as directory:
            path = Path(directory) / 'debug.log'
            logger = DebugLogger(path, options=LoggingOptions(use_time_delta=False, write_to_log=True, project_prefix='App'),
                                 sinks=[events.append], presenter=lambda *args: dialogs.append(args))
            logger.log_debug(Severity.WARNING, f'Open {CANARY}', f'Failed: {FOLDER}/{CANARY}.epub', popup=True)
            with self.assertRaises(DebugException) as raised:
                logger.log_debug(Severity.CRITICAL, 'Read', OSError(2, 'No such file', f'{FOLDER}/{CANARY}.epub'))
            written = path.read_text()
        for text in [written, str(raised.exception)] + [field for event in events for field in (event.title, event.message, event.text, event.colored)]:
            self.assertNotIn(CANARY, text); self.assertNotIn(FOLDER, text)
        self.assertIn('[private]', events[0].message)
        # The user still sees their own message on screen.
        self.assertIn(CANARY, dialogs[0][1])

    def test_logging_messages_arguments_and_tracebacks_are_scrubbed_once_installed(self):
        self.values.add_path(f'{FOLDER}/{CANARY}.mkv')
        privacy.install(streams=False); self.addCleanup(privacy.uninstall)
        stream = io.StringIO()
        handler = logging.StreamHandler(stream)
        logger = logging.getLogger('commonutils.private-test'); logger.addHandler(handler); logger.propagate = False
        self.addCleanup(logger.removeHandler, handler)
        logger.warning('opening %s in %r', f'{CANARY}.mkv', FOLDER)
        try:
            open(f'/nonexistent-{FOLDER}/{CANARY}.mkv')
        except OSError:
            logger.exception('read failed')
        logger.error('stack', stack_info=True, extra={})
        text = stream.getvalue()
        self.assertIn('Traceback', text)
        self.assertNotIn(CANARY, text); self.assertNotIn(FOLDER, text)
        privacy.install(streams=False)  # Idempotent.
        self.assertIsInstance(logging.getLogRecordFactory(), privacy._ScrubbingFactory)
        self.assertNotIsInstance(logging.getLogRecordFactory().factory, privacy._ScrubbingFactory)

    def test_standard_streams_are_scrubbed_and_restored(self):
        self.values.add(CANARY)
        captured = io.StringIO()
        original, sys.stdout = sys.stdout, captured
        try:
            privacy.install()
            print('printed', CANARY)
            sys.stdout.writelines([CANARY, '\n'])
            self.assertIs(sys.stdout.wrapped, captured)
            privacy.uninstall()
            self.assertIs(sys.stdout, captured)
        finally:
            privacy.uninstall(); sys.stdout = original
        self.assertNotIn(CANARY, captured.getvalue())
        self.assertIn('printed [private]', captured.getvalue())

    def test_protected_processes_withhold_exception_messages_everywhere(self):
        import threading, traceback
        privacy.install(streams=False); self.addCleanup(privacy.uninstall)
        privacy.protect(True); self.addCleanup(privacy.protect, False)
        def failure():
            try:
                open(f'/nonexistent/{FOLDER}/{CANARY}.cbz')
            except OSError as error:
                raise RuntimeError(f'could not open {CANARY}') from error
        try:
            failure()
        except RuntimeError:
            formatted = traceback.format_exc()
            stream = io.StringIO(); traceback.print_exc(file=stream)
            record = logging.LogRecord('x', logging.ERROR, __file__, 1, 'failed', None, sys.exc_info())
            logged = logging.Formatter().format(privacy.scrub_record(record))
            captured = io.StringIO(); original = sys.stderr; sys.stderr = captured
            try:
                sys.excepthook(*sys.exc_info())
            finally:
                sys.stderr = original
        thread_output = io.StringIO(); original = sys.stderr; sys.stderr = thread_output
        try:
            worker = threading.Thread(target=failure, name='worker'); worker.start(); worker.join()
        finally:
            sys.stderr = original
        for text in (formatted, stream.getvalue(), logged, captured.getvalue(), thread_output.getvalue()):
            self.assertIn('Traceback', text)
            self.assertIn('FileNotFoundError: ' + privacy.WITHHELD, text)
            self.assertIn('RuntimeError: ' + privacy.WITHHELD, text)
            self.assertIn('in failure', text)  # Code locations stay.
            self.assertNotIn(CANARY, text); self.assertNotIn(FOLDER, text)
        privacy.protect(lambda: 1 / 0)  # A failing test counts as protected.
        self.assertTrue(privacy.protected())
        privacy.protect(False)
        self.assertIn(CANARY, ''.join(traceback.format_exception_only(OSError(CANARY))))

    def test_protected_processes_withhold_the_handled_exception_from_streams_and_logs(self):
        privacy.protect(True); self.addCleanup(privacy.protect, False)
        captured, events, logged = io.StringIO(), [], io.StringIO()
        stream = privacy.ScrubbingStream(captured)
        logger = DebugLogger(options=LoggingOptions(use_time_delta=False), sinks=[events.append])
        error = OSError(2, 'No such file or directory', f'/private/{FOLDER}/{CANARY}.mkv')
        try:
            raise RuntimeError(f'cannot open {CANARY}') from error
        except RuntimeError as failure:
            # A UI toolkit's handler printing, and a host logging, the exception itself.
            print('Error in handler:', failure, file=stream)
            print(f'cause: {failure.__cause__}', file=stream)
            logger.log_debug(Severity.ERROR, 'Reader', f'Cannot read page: {failure!r}')
            # An event loop's report names the exception in its message and passes exc_info.
            record = logging.LogRecord('asyncio', logging.ERROR, __file__, 1, 'Task exception was never retrieved\nfuture: <Task exception=%r>',
                                       (failure,), (RuntimeError, failure, failure.__traceback__))
            logged.write(logging.Formatter().format(privacy.scrub_record(record)))
        for text in (captured.getvalue(), events[0].text, logged.getvalue()):
            self.assertNotIn(CANARY, text); self.assertNotIn(FOLDER, text)
            self.assertIn(privacy.WITHHELD, text)
        self.assertIn('Error in handler:', captured.getvalue())
        self.assertIn('Task exception was never retrieved', logged.getvalue())
        # Outside exception handling, and in an unprotected process, text is untouched.
        print(CANARY, file=stream)
        self.assertTrue(captured.getvalue().endswith(CANARY + '\n'))
        privacy.protect(False)
        try:
            raise ValueError(CANARY)
        except ValueError as failure:
            self.assertEqual(privacy.withhold(f'{failure}'), CANARY)

    def test_protected_processes_keep_only_the_kind_of_library_messages_and_warnings(self):
        import warnings
        privacy.install(streams=False, exceptions=False, own_loggers=('host',))
        self.addCleanup(privacy.uninstall)
        privacy.protect(True); self.addCleanup(privacy.protect, False)
        logged = io.StringIO()
        handler = logging.StreamHandler(logged)
        for name in ('parser.reader', 'host.reader'):
            logger = logging.getLogger(name)
            logger.addHandler(handler); logger.propagate = False
            self.addCleanup(logger.removeHandler, handler)
        # A document parser quoting a title it read, and the host's own fixed-text log.
        logging.getLogger('parser.reader').warning('Unknown destination: %r', CANARY)
        logging.getLogger('host.reader').warning('Outline unavailable')
        self.assertNotIn(CANARY, logged.getvalue())
        self.assertIn(privacy.WITHHELD, logged.getvalue())
        self.assertIn('Outline unavailable', logged.getvalue())
        shown = io.StringIO()
        warnings.showwarning(f'Duplicate name: {CANARY!r}', UserWarning, 'zipfile.py', 7, shown)
        self.assertEqual(shown.getvalue(), f'zipfile.py:7: UserWarning: {privacy.WITHHELD}\n')
        privacy.protect(False)
        logging.getLogger('parser.reader').warning('Unknown destination: %r', 'Chapter')
        self.assertIn("'Chapter'", logged.getvalue())

    def test_uninstall_restores_the_default_hooks(self):
        import threading, traceback
        privacy.install(); privacy.uninstall()
        self.assertIs(sys.excepthook, sys.__excepthook__)
        self.assertIs(threading.excepthook, threading.__excepthook__)
        self.assertIs(sys.unraisablehook, sys.__unraisablehook__)
        self.assertIs(traceback.TracebackException.format_exception_only, privacy._original_format_exception_only)


if __name__ == '__main__':
    unittest.main()
