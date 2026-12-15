"""Sparse preference files: a stored value is a choice the person made.

A preference file keeps only the values someone chose. Reading falls back to
typed defaults. ``is_set`` tells an explicit choice, even one equal to its
default, from a value that follows the default, and ``reset`` removes the
stored value so the default applies again. Settings screens show their
reset-to-default control exactly when ``is_set`` is true.

``INIPreferenceFile`` keeps one INI section and preserves the rest of the file.
``JSONPreferenceFile`` keeps one JSON object and preserves keys it does not own.
Both refuse symbolic links, keep their size bounded and refuse to overwrite a
file that changed on disk since it was read.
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

from dataclasses import dataclass
import json
from math import isfinite
from pathlib import Path
from types import MethodType
import weakref

from ..persistence import atomic_write_bytes

DEFAULT_MAX_BYTES = 64 * 1024


@dataclass(frozen=True)
class Preference:
    """One typed preference: its default, and optional choices or bounds.

    ``decode`` turns a stored value (INI text or a JSON value) into the
    default's type and raises ``ValueError`` for anything out of range.
    ``encode`` gives the INI text for a value.
    """
    key: str
    default: object
    choices: tuple = ()
    minimum: float | None = None
    maximum: float | None = None

    def decode(self, stored):
        kind = type(self.default)
        if kind is bool:
            if isinstance(stored, bool):
                value = stored
            elif isinstance(stored, str) and stored.strip().lower() in ('true', 'false'):
                value = stored.strip().lower() == 'true'
            else:
                raise ValueError(f'{self.key} must be true or false.')
        elif kind is int:
            if isinstance(stored, bool) or not isinstance(stored, (int, str)):
                raise ValueError(f'{self.key} must be a whole number.')
            value = int(stored)
        elif kind is float:
            if isinstance(stored, bool) or not isinstance(stored, (int, float, str)):
                raise ValueError(f'{self.key} must be a number.')
            value = float(stored)
            if not isfinite(value):
                raise ValueError(f'{self.key} must be a finite number.')
        else:
            if not isinstance(stored, str):
                raise ValueError(f'{self.key} must be text.')
            value = stored
        return self.validate(value)

    def validate(self, value):
        if self.choices and value not in self.choices:
            raise ValueError(f'{self.key} must be one of the offered choices.')
        if self.minimum is not None and value < self.minimum:
            raise ValueError(f'{self.key} is below its minimum.')
        if self.maximum is not None and value > self.maximum:
            raise ValueError(f'{self.key} is above its maximum.')
        return value

    def encode(self, value):
        value = self.decode(value) if isinstance(value, str) and type(self.default) is not str else value
        self.validate(value)
        if isinstance(value, bool):
            return 'true' if value else 'false'
        return str(value)


def preference_schema(preferences):
    """Index ``Preference`` entries (or ``key: default`` pairs) by key."""
    if isinstance(preferences, dict):
        preferences = [entry if isinstance(entry, Preference) else Preference(key, entry)
                       for key, entry in preferences.items()]
    schema = {}
    for entry in preferences:
        if entry.key in schema:
            raise ValueError(f'Duplicate preference: {entry.key}')
        schema[entry.key] = entry
    return schema


class PreferenceObservers:
    """Callbacks told which keys a save stored or removed.

    Bound methods are held weakly, so a settings row that registers its own
    ``refresh`` goes away with its page. ``observe`` returns a function that
    stops the callback.
    """

    def __init__(self):
        self._callbacks = []

    def observe(self, callback):
        reference = weakref.WeakMethod(callback) if isinstance(callback, MethodType) else (lambda: callback)
        self._callbacks.append(reference)

        def stop():
            if reference in self._callbacks:
                self._callbacks.remove(reference)
        return stop

    def notify(self, keys):
        keys = frozenset(keys)
        if not keys:
            return
        for reference in list(self._callbacks):
            callback = reference()
            if callback is None:
                self._callbacks.remove(reference)
            else:
                callback(keys)


class PreferenceFile:
    """Shared read/write rules; subclasses parse and format one file type."""

    def __init__(self, path, preferences=(), *, max_bytes=DEFAULT_MAX_BYTES):
        self.path = Path(path)
        self.schema = preference_schema(preferences)
        self.max_bytes = max_bytes
        self.original = None
        self.stored = {}
        self.observers = PreferenceObservers()
        self.reload()

    def observe(self, callback):
        """Call ``callback(keys)`` after each save that stores or removes keys."""
        return self.observers.observe(callback)

    # Reading ---------------------------------------------------------------------------------------------------------

    def _read_bytes(self):
        if self.path.is_symlink():
            raise ValueError('Preferences cannot be a symbolic link.')
        if not self.path.exists():
            return None
        with self.path.open('rb') as stream:
            data = stream.read(self.max_bytes + 1)
        if len(data) > self.max_bytes:
            raise ValueError('Preferences exceed the size limit.')
        return data

    def reload(self):
        """Read the explicit values again; a missing file has none."""
        data = self._read_bytes()
        self.original = data
        self.stored = self._parse(data) if data is not None else {}
        return self.stored

    def is_set(self, key):
        """True when the person chose this value, even if it equals the default."""
        return key in self.stored

    def explicit_keys(self):
        return set(self.stored)

    def default(self, key):
        """The value that applies while ``key`` is not stored."""
        return self.schema[key].default

    def value(self, key):
        """The stored value in its default's type, else the default."""
        preference = self.schema[key]
        if key not in self.stored:
            return preference.default
        try:
            return preference.decode(self.stored[key])
        except (TypeError, ValueError, OverflowError):
            return preference.default

    def values(self):
        return {key: self.value(key) for key in self.schema}

    # Writing ---------------------------------------------------------------------------------------------------------

    def set(self, **changes):
        """Store each value explicitly, even when it equals the default."""
        self.write(changes)

    def reset(self, *keys):
        """Remove stored values so their defaults apply again."""
        self.write({}, remove=keys)

    def write(self, changes, *, remove=(), validate=None):
        """Store ``changes`` and drop ``remove`` in one atomic, checked save.

        ``validate`` receives the resulting explicit values before anything is
        written; raise from it to refuse the save.
        """
        remove = tuple(key for key in remove if key in self.stored and key not in changes)
        if not changes and not remove:
            return False
        encoded = {key: self._encode(key, value) for key, value in changes.items()}
        stored = {key: value for key, value in self.stored.items() if key not in remove}
        stored.update(encoded)
        if validate is not None:
            validate(dict(stored))
        data = self._format(encoded, remove)
        if len(data) > self.max_bytes:
            raise ValueError('Preferences exceed the size limit.')
        original = self.original

        def unchanged():
            if self._read_bytes() != original:
                raise OSError('Preferences changed on disk; reload before saving.')

        self.path.parent.mkdir(parents=True, exist_ok=True)
        atomic_write_bytes(self.path, data, validate=unchanged)
        self.original, self.stored = data, self._parse(data)
        self.observers.notify({*encoded, *remove})
        return True

    def _encode(self, key, value):
        preference = self.schema.get(key)
        return preference.encode(value) if preference is not None else value

    def _parse(self, data):
        raise NotImplementedError

    def _format(self, changes, remove):
        raise NotImplementedError


class INIPreferenceFile(PreferenceFile):
    """Preferences in one section of an INI file; other text stays as written."""

    def __init__(self, path, preferences=(), *, section, max_bytes=DEFAULT_MAX_BYTES):
        self.section = section
        self.text = ''
        super().__init__(path, preferences, max_bytes=max_bytes)

    def _parse(self, data):
        from ..formats.iniType import INIFile
        self.text = data.decode('utf-8-sig')
        parser = INIFile.parse(self.text)
        return dict(parser[self.section]) if parser.has_section(self.section) else {}

    def _format(self, changes, remove):
        from ..formats.iniType import INIFile
        from .layered import remove_fields
        text = remove_fields(self.text, {(self.section, key) for key in remove}) if remove else self.text
        text = INIFile.updated_text(text, {(self.section, key): value for key, value in changes.items()})
        bom = b'\xef\xbb\xbf' if self.original and self.original.startswith(b'\xef\xbb\xbf') else b''
        return bom + text.encode('utf-8')


class JSONPreferenceFile(PreferenceFile):
    """Preferences in a JSON object; keys outside the schema are kept untouched."""

    document = None

    def _parse(self, data):
        value = json.loads(data.decode('utf-8-sig'))
        if not isinstance(value, dict):
            raise ValueError('Preferences must be a JSON object.')
        self.document = value
        return {key: item for key, item in value.items() if key in self.schema}

    def reload(self):
        self.document = {}
        return super().reload()

    def other(self, key, default=None):
        """A value this file keeps for its owner but that is not a preference."""
        return self.document.get(key, default)

    def _encode(self, key, value):
        preference = self.schema.get(key)
        if preference is None:
            return value
        return preference.validate(preference.decode(value))

    def _format(self, changes, remove):
        document = {key: value for key, value in self.document.items() if key not in remove}
        document.update(changes)
        return json.dumps(document, ensure_ascii=False, allow_nan=False).encode('utf-8')
