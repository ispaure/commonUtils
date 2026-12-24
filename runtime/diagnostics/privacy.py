"""Keep private values out of every diagnostic sink: mark them, register them, scrub what is written.

Two complementary guards:

* ``Private(value)`` marks one value at the call site. It formats only as ``[private]`` (or a
  caller-chosen safe token), so ``f'{Private(path)}'``, ``%s`` and ``str()`` never reveal it.
* ``private_values`` is a process-wide registry of values (names, paths, path prefixes) that must
  not appear in any diagnostic text. ``scrub(text)`` replaces each with ``[private]``. The
  diagnostics logger always scrubs; ``install()`` extends that to the standard ``logging`` module
  (messages, arguments, exception tracebacks and stack info) and to ``sys.stdout``/``sys.stderr``.

Registered values stay registered until ``forget`` or ``clear``: a value that was private earlier in
the process stays out of later diagnostics. Values shorter than ``MINIMUM_LENGTH`` are ignored so a
one- or two-character name cannot erase ordinary log text. Scrubbing complements, and never
replaces, not logging private values in the first place.
"""

# ----------------------------------------------------------------------------------------------------------------------
# AUTHORSHIP INFORMATION - THIS FILE BELONGS TO MARC-ANDRE VOYER HELPER FUNCTIONS CODEBASE

__author__ = 'Marc-André Voyer'
__copyright__ = 'Copyright (C) 2020-2026, Marc-André Voyer'
__license__ = "MIT License"
__maintainer__ = 'Marc-André Voyer'
__email__ = 'marcandre.voyer@gmail.com'
__status__ = 'Production'

# ----------------------------------------------------------------------------------------------------------------------

from contextlib import contextmanager
from pathlib import PurePosixPath, PureWindowsPath
from threading import RLock
from urllib.parse import quote
import logging
import re
import sys
import threading
import traceback
import warnings


PLACEHOLDER = '[private]'
MINIMUM_LENGTH = 3


class Private:
    """A value that never formats as itself; ``.value`` is for code, never for text."""
    __slots__ = ('value', 'token')

    def __init__(self, value, token=None):
        self.value = value.value if isinstance(value, Private) else value
        self.token = token

    def __str__(self):
        return f'[private:{self.token}]' if self.token else PLACEHOLDER

    __repr__ = __str__

    def __format__(self, spec):
        return str(self)

    def __eq__(self, other):
        return isinstance(other, Private) and other.value == self.value

    def __hash__(self):
        return hash((Private, self.value))


def reveal(value):
    """The real value behind a ``Private`` (or the value itself), for code that must use it."""
    return value.value if isinstance(value, Private) else value


def _variants(value):
    """The spellings a value takes in text: as is, repr-escaped, URL-quoted, with either separator."""
    text = str(value)
    found = {text, text.replace('\\', '\\\\'), quote(text, safe='/:'), quote(text, safe='')}
    if '\\' in text:
        found.add(text.replace('\\', '/'))
    if '/' in text:
        found.add(text.replace('/', '\\'))
    return {item for item in found if len(item) >= MINIMUM_LENGTH}


def path_parts(path, root=None):
    """A path, and each component below ``root`` with its stem: what a log line can quote of it.

    Components of ``root`` itself (``/Users``, a cache folder) are not private; only the path and
    what lies below the root are. An ``rclone`` ``remote:path`` counts its remote as the root.
    """
    text = str(reveal(path))
    parts = {text}
    remote, separator, rest = text.partition(':')
    tail = rest if separator and '/' not in remote and '\\' not in remote and len(remote) > 1 else text
    if root is not None:
        base = str(reveal(root)).rstrip('/\\')
        if tail.startswith(base):
            tail = tail[len(base):]
    for flavour in (PurePosixPath, PureWindowsPath):
        for component in flavour(tail).parts:
            component = component.strip('/\\')
            if component and component not in ('.', '..'):
                parts.add(component)
                stem = flavour(component).stem
                if stem:
                    parts.add(stem)
    return parts


def _trie_pattern(words):
    """One regular expression matching any of ``words``, longest first, built from a character trie."""
    trie = {}
    for word in words:
        node = trie
        for character in word:
            node = node.setdefault(character, {})
        node[''] = True

    def build(node):
        end = node.get('') is True
        branches = [re.escape(character) + build(child) for character, child in sorted(node.items()) if character]
        if not branches:
            return ''
        body = branches[0] if len(branches) == 1 else '(?:' + '|'.join(branches) + ')'
        if end:
            return '(?:' + body + ')?'
        return body

    return '(?:' + build(trie) + ')'


class PrivateValues:
    """A thread-safe registry of values to scrub, with one compiled pattern rebuilt on change."""

    def __init__(self):
        self._lock = RLock()
        self._values = {}
        self._prefixes = {}
        self._pattern = None

    def add(self, *values, prefixes=()):
        """Register exact values and prefixes; text after a prefix, to the line's end or a quote, is private."""
        with self._lock:
            for value in values:
                if value is None:
                    continue
                for variant in _variants(reveal(value)):
                    self._values[variant] = self._values.get(variant, 0) + 1
            for prefix in prefixes:
                if prefix is None:
                    continue
                for variant in _variants(reveal(prefix)):
                    self._prefixes[variant] = self._prefixes.get(variant, 0) + 1
            self._pattern = None

    def add_path(self, path, root=None):
        """Register a path with every component (below ``root``) and stem, so no part of it can be quoted."""
        self.add(*path_parts(path, root))

    def forget(self, *values, prefixes=()):
        with self._lock:
            for store, items in ((self._values, values), (self._prefixes, prefixes)):
                for value in items:
                    for variant in _variants(reveal(value)):
                        if store.get(variant, 0) > 1:
                            store[variant] -= 1
                        else:
                            store.pop(variant, None)
            self._pattern = None

    def clear(self):
        with self._lock:
            self._values.clear(); self._prefixes.clear(); self._pattern = None

    @contextmanager
    def scope(self, *values, prefixes=()):
        """Register values only for the block; for values that are private only while it runs."""
        self.add(*values, prefixes=prefixes)
        try:
            yield self
        finally:
            self.forget(*values, prefixes=prefixes)

    def __bool__(self):
        with self._lock:
            return bool(self._values or self._prefixes)

    def __contains__(self, value):
        with self._lock:
            return str(reveal(value)) in self._values

    def _compiled(self):
        with self._lock:
            if self._pattern is None and (self._values or self._prefixes):
                # Prefixes first: they also hide the rest of the line. A trie keeps thousands of
                # registered names fast and always prefers the longest match.
                alternatives = [_trie_pattern(self._prefixes) + r"[^\n'\"]*"] if self._prefixes else []
                if self._values:
                    alternatives.append(_trie_pattern(self._values))
                self._pattern = re.compile('|'.join(alternatives))
            return self._pattern

    def scrub(self, text):
        """``text`` with every registered value and everything after a registered prefix replaced."""
        if not isinstance(text, str):
            text = str(text)
        pattern = self._compiled()
        return pattern.sub(PLACEHOLDER, text) if pattern is not None else text


private_values = PrivateValues()
scrub = private_values.scrub


# ---- protected processes --------------------------------------------------------------------------------------------

_protected = [lambda: False]


def protect(predicate):
    """Name the host's test for a protected process, such as one holding private credentials.

    While it returns true (or raises), every traceback formatted in the process keeps the exception
    type and the code locations but withholds the exception's message, which can carry a path or a
    name nobody registered (``str(OSError)`` names its file). ``protect(True)`` or ``protect(False)``
    fixes the answer.
    """
    _protected[0] = predicate if callable(predicate) else (lambda: bool(predicate))


def protected():
    try:
        return bool(_protected[0]())
    except Exception:
        return True


WITHHELD = '[message withheld in a protected process]'
_original_format_exception_only = traceback.TracebackException.format_exception_only


def _type_name(exception):
    name = getattr(exception, 'exc_type_str', None)
    if name:
        return name
    kind = exception.__dict__.get('exc_type') or exception.__dict__.get('_exc_type')
    if kind is None:
        return 'Exception'
    module = getattr(kind, '__module__', '')
    return kind.__qualname__ if module in ('builtins', '__main__', None) else f'{module}.{kind.__qualname__}'


def _format_exception_only(self, *args, **kwargs):
    if not protected():
        yield from _original_format_exception_only(self, *args, **kwargs)
        return
    yield f'{_type_name(self)}: {WITHHELD}\n'


def _exception_texts(error):
    """The texts an exception, its causes and its contexts show: ``str``, ``repr``, arguments, file names."""
    texts, seen = set(), set()
    pending = [error]
    while pending:
        error = pending.pop()
        if error is None or id(error) in seen:
            continue
        seen.add(id(error))
        for text in (_safe(str, error), _safe(repr, error), *(_safe(str, argument) for argument in getattr(error, 'args', ())),
                     *(_safe(repr, argument) for argument in getattr(error, 'args', ()))):
            if text:
                texts.add(text)
        for name in ('filename', 'filename2'):
            value = getattr(error, name, None)
            if value is not None:
                texts.update(_variants(value))
        pending += [error.__cause__, error.__context__, *getattr(error, 'exceptions', ())]
    return sorted((text for text in texts if len(text) >= MINIMUM_LENGTH), key=len, reverse=True)


def _safe(render, value):
    try:
        return render(value)
    except Exception:
        return ''


def withhold(text, error=None):
    """``text`` without the message of ``error`` (default: the exception being handled) in a protected process.

    Covers ``print('failed:', error)`` and messages that embed an exception's ``str`` or ``repr``.
    """
    if error is None:
        error = sys.exc_info()[1]
    if error is None or not isinstance(text, str) or not protected():
        return text
    for value in _exception_texts(error):
        text = text.replace(value, WITHHELD)
    return text


def _excepthook(kind, value, trace):
    traceback.print_exception(kind, value, trace, file=sys.stderr)


def _thread_excepthook(arguments):
    if arguments.exc_type is SystemExit:
        return
    name = arguments.thread.name if arguments.thread is not None else 'unknown'
    print(f'Exception in thread {name}:', file=sys.stderr)
    traceback.print_exception(arguments.exc_type, arguments.exc_value, arguments.exc_traceback, file=sys.stderr)


def _unraisablehook(unraisable):
    # The object's repr can name private content; only its type is shown.
    print(f'Exception ignored in: {type(unraisable.object).__name__} object', file=sys.stderr)
    if unraisable.exc_type is not None:
        traceback.print_exception(unraisable.exc_type, unraisable.exc_value, unraisable.exc_traceback, file=sys.stderr)


# ---- standard logging -----------------------------------------------------------------------------------------------

_formatter = logging.Formatter()


def scrub_record(record, values=private_values):
    """Render a record's message and traceback now, scrubbed, so no handler formats the originals."""
    try:
        message = record.getMessage()
    except Exception:  # A malformed record keeps its own failure path.
        return record
    error = record.exc_info[1] if isinstance(record.exc_info, tuple) else None
    if _foreign(record.name) and protected():
        # A library's message can quote the content it parses (a document's titles, an
        # archive's member names), which nobody registered: keep where and how bad, not what.
        kind = f' ({type(error).__name__})' if error is not None else ''
        record.msg, record.args = WITHHELD + kind, None
        record.exc_info = record.exc_text = record.stack_info = None
        return record
    record.msg, record.args = values.scrub(withhold(message, error)), None
    if record.exc_info and not record.exc_text:
        record.exc_text = _formatter.formatException(record.exc_info)
    if record.exc_text:
        record.exc_text = values.scrub(withhold(record.exc_text, error))
    if record.stack_info:
        record.stack_info = values.scrub(record.stack_info)
    return record


class _ScrubbingFactory:
    def __init__(self, factory, values):
        self.factory, self.values = factory, values

    def __call__(self, *args, **kwargs):
        return scrub_record(self.factory(*args, **kwargs), self.values)


# ---- standard streams -----------------------------------------------------------------------------------------------

class ScrubbingStream:
    """A text stream that scrubs each write and otherwise behaves as the stream it wraps."""

    def __init__(self, stream, values=private_values):
        self._stream, self._values = stream, values

    def write(self, text):
        if isinstance(text, str):
            text = withhold(text)
            if self._values:
                text = self._values.scrub(text)
        return self._stream.write(text)

    def writelines(self, lines):
        for line in lines:
            self.write(line)

    @property
    def wrapped(self):
        return self._stream

    def __getattr__(self, name):
        return getattr(self._stream, name)


_own_loggers = [None]  # None: every logger is the host's own.


def _foreign(name):
    own = _own_loggers[0]
    if own is None:
        return False
    return not any(name == prefix or name.startswith(prefix + '.') for prefix in own)


_original_showwarning = warnings.showwarning


def _showwarning(message, category, filename, lineno, file=None, line=None):
    if not protected():
        return _original_showwarning(message, category, filename, lineno, file, line)
    # A warning's text can quote content (a duplicate archive member's name, say).
    stream = file if file is not None else sys.stderr
    if stream is not None:
        try:
            stream.write(f'{filename}:{lineno}: {category.__name__}: {WITHHELD}\n')
        except OSError:
            pass


def install(values=private_values, *, streams=True, exceptions=True, own_loggers=None):
    """Scrub the standard ``logging`` module and, with ``streams``, ``sys.stdout`` and ``sys.stderr``.

    With ``exceptions``, every traceback (``traceback``, ``logging``'s ``exc_info``, uncaught
    exceptions in any thread, unraisable ones) goes through the protected-process rule of
    ``protect``. In a protected process, ``warnings`` show only their category and location.
    ``own_loggers`` names the logger prefixes of the host's own code; while protected, records
    from every other logger keep only their logger, level and exception type. Idempotent. Call
    it once at startup, before private values can be logged; the diagnostics logger scrubs
    without it.
    """
    if own_loggers is not None:
        _own_loggers[0] = tuple(own_loggers)
    if warnings.showwarning is not _showwarning:
        warnings.showwarning = _showwarning
    if exceptions:
        traceback.TracebackException.format_exception_only = _format_exception_only
        sys.excepthook, threading.excepthook, sys.unraisablehook = _excepthook, _thread_excepthook, _unraisablehook
    factory = logging.getLogRecordFactory()
    if not isinstance(factory, _ScrubbingFactory):
        logging.setLogRecordFactory(_ScrubbingFactory(factory, values))
    if streams:
        for name in ('stdout', 'stderr'):
            stream = getattr(sys, name)
            if stream is not None and not isinstance(stream, ScrubbingStream):
                setattr(sys, name, ScrubbingStream(stream, values))


def uninstall():
    """Undo ``install`` (for tests)."""
    _own_loggers[0] = None
    if warnings.showwarning is _showwarning:
        warnings.showwarning = _original_showwarning
    traceback.TracebackException.format_exception_only = _original_format_exception_only
    if sys.excepthook is _excepthook:
        sys.excepthook = sys.__excepthook__
    if threading.excepthook is _thread_excepthook:
        threading.excepthook = threading.__excepthook__
    if sys.unraisablehook is _unraisablehook:
        sys.unraisablehook = sys.__unraisablehook__
    factory = logging.getLogRecordFactory()
    if isinstance(factory, _ScrubbingFactory):
        logging.setLogRecordFactory(factory.factory)
    for name in ('stdout', 'stderr'):
        stream = getattr(sys, name)
        if isinstance(stream, ScrubbingStream):
            setattr(sys, name, stream.wrapped)
