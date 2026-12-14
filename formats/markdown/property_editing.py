"""Typed property editing over the basic frontmatter subset.

Property types are text, multitext, number, checkbox, date,
datetime, tags and aliases. A host can keep type assignments in a JSON
document (``{"types": {name: kind}}``); it reads and writes that document and
passes its text here. Everything is pure: no filesystem, library or UI state.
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
from datetime import date, datetime
from pathlib import PurePosixPath
from urllib.parse import quote, urlsplit
import json
import re

from .properties import (RawYAML, split_frontmatter, parse_properties, parse_property_value,
                         replace_property, _records, _lines, _key)

# Order shown in the property type menu.
PROPERTY_TYPES = (('text', 'Text'), ('multitext', 'List'), ('number', 'Number'), ('checkbox', 'Checkbox'),
                  ('date', 'Date'), ('datetime', 'Date & time'), ('tags', 'Tags'), ('aliases', 'Aliases'))
TYPE_LABELS = dict(PROPERTY_TYPES)
LIST_TYPES = frozenset(('multitext', 'tags', 'aliases'))
# Values outside the basic subset stay raw; they are shown but edited as YAML.
YAML_TYPE = 'yaml'
TYPE_LABELS[YAML_TYPE] = 'YAML'

_WIKI = re.compile(r'\[\[([^\]\n|#]*)(#[^\]\n|]*)?(?:\|([^\]\n]+))?\]\]')
_URL = re.compile(r'https?://[^\s<>"\]]+')


@dataclass(frozen=True)
class PropertyRow:
    name: str
    kind: str
    value: object

    @property
    def label(self):
        return TYPE_LABELS[self.kind]

    @property
    def items(self):
        """List entries for list types; scalars become a one-item list."""
        if self.value is None:
            return []
        if isinstance(self.value, list):
            return [display_text(item) for item in self.value]
        return [display_text(self.value)]

    @property
    def text(self):
        return display_text(self.value)


def display_text(value):
    if value is None:
        return ''
    if isinstance(value, bool):
        return 'true' if value else 'false'
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    if isinstance(value, RawYAML):
        return value.text
    if isinstance(value, list):
        return ', '.join(display_text(item) for item in value)
    return str(value)


# -- Type assignment documents ({"types": {name: kind}}) ------------------------------------------------------------

def type_assignments(text):
    """Read ``{"types": {name: kind}}``; unknown kinds and malformed JSON are ignored."""
    if not text:
        return {}
    try:
        data = json.loads(text)
    except ValueError:
        return {}
    types = data.get('types') if isinstance(data, dict) else None
    if not isinstance(types, dict):
        return {}
    return {name: kind for name, kind in types.items() if isinstance(name, str) and kind in TYPE_LABELS}


def assign_type(text, name, kind):
    """Return the type assignment document with one assignment changed; keep every other key."""
    if kind not in TYPE_LABELS or kind == YAML_TYPE:
        raise ValueError(f'Unknown property type: {kind}')
    try:
        data = json.loads(text) if text else {}
    except ValueError as error:
        raise ValueError('The property types file is not valid JSON.') from error
    if not isinstance(data, dict):
        raise ValueError('The property types file is not a JSON object.')
    types = data.get('types')
    if not isinstance(types, dict):
        types = data['types'] = {}
    types[name] = kind
    return json.dumps(data, indent=2, ensure_ascii=False) + '\n'


class PropertyTypes:
    """Type assignments shared by a document host.

    ``save(name, kind)`` persists one assignment (for example by merging it into
    the host's current type assignment document with :func:`assign_type`) and
    may return the document's new text. Without ``save`` assignments last for the session, which
    keeps a chosen type even while the value is still empty.
    """

    def __init__(self, text=None, save=None):
        self.text = text or ''
        self.save = save
        self.assigned = type_assignments(self.text)

    @property
    def persistent(self):
        return self.save is not None

    def get(self, name):
        return self.assigned.get(name) or self.assigned.get(name.lower())

    def assign(self, name, kind):
        if kind not in TYPE_LABELS or kind == YAML_TYPE:
            raise ValueError(f'Unknown property type: {kind}')
        if self.get(name) == kind:
            return
        if self.save is not None:
            updated = self.save(name, kind)
            if isinstance(updated, str):
                self.text = updated
                self.assigned.update(type_assignments(updated))
        self.assigned[name] = kind


# -- Types and conversion ---------------------------------------------------------------------------------------------

def _scalar_list(value):
    # Non-text items would be rewritten as quoted text by list edits; keep them raw.
    return isinstance(value, list) and all(isinstance(item, str) for item in value)


def infer_type(name, value):
    lower = name.lower()
    if isinstance(value, RawYAML) or (isinstance(value, list) and not _scalar_list(value)):
        return YAML_TYPE
    if lower in ('tags', 'tag'):
        return 'tags'
    if lower in ('aliases', 'alias'):
        return 'aliases'
    if lower == 'cssclasses':
        return 'multitext'
    if isinstance(value, bool):
        return 'checkbox'
    if isinstance(value, datetime):
        return 'datetime'
    if isinstance(value, date):
        return 'date'
    if isinstance(value, (int, float)):
        return 'number'
    if isinstance(value, list):
        return 'multitext'
    return 'text'


def property_kind(name, value, types=None):
    """An assigned type wins unless the value is complex YAML."""
    inferred = infer_type(name, value)
    if inferred == YAML_TYPE:
        return inferred
    assigned = types.get(name) if types is not None else None
    return assigned if assigned in TYPE_LABELS else inferred


def property_rows(text, types=None):
    """Rows in document order; raises ValueError for unsupported frontmatter."""
    parts = split_frontmatter(text)
    if not parts.present:
        return []
    return [PropertyRow(name, property_kind(name, value, types), value)
            for name, value in parse_properties(parts).items()]


def _parse_date(text, kind):
    text = text.strip()
    if not text:
        return None
    try:
        if kind == 'date':
            return date.fromisoformat(text[:10])
        moment = datetime.fromisoformat(text.replace('Z', '+00:00') if text.endswith('Z') else text)
        return moment.replace(second=0, microsecond=0) if moment.second == 0 else moment
    except ValueError as error:
        hint = 'YYYY-MM-DD' if kind == 'date' else 'YYYY-MM-DDTHH:MM'
        raise ValueError(f'Enter a date as {hint}.') from error


def _clean_item(text, kind):
    item = text.strip()
    if kind == 'tags':
        item = item.lstrip('#').strip().replace(' ', '-')
    return item


def parse_input(kind, text):
    """Convert typed field input to a stored value; empty input stores an empty value."""
    if kind in LIST_TYPES:
        items = text if isinstance(text, list) else str(text).splitlines()
        return [cleaned for cleaned in (_clean_item(str(item), kind) for item in items) if cleaned]
    if kind == 'checkbox':
        if isinstance(text, bool):
            return text
        lowered = str(text).strip().lower()
        if lowered not in ('true', 'false'):
            raise ValueError('A checkbox value must be true or false.')
        return lowered == 'true'
    text = '' if text is None else str(text)
    if kind == 'text':
        return text if text.strip() else None
    if kind == 'number':
        if not text.strip():
            return None
        value = parse_property_value(text.strip())
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError('Enter a number.')
        return value
    if kind in ('date', 'datetime'):
        return _parse_date(text, kind)
    raise ValueError('Edit complex YAML values with Edit YAML or Source mode.')


def convert_value(value, kind):
    """Best-effort conversion when a property changes type; never raises."""
    if isinstance(value, RawYAML):
        return value
    if kind in LIST_TYPES:
        if value is None or value == '':
            return []
        items = value if isinstance(value, list) else [value]
        return parse_input(kind, [display_text(item) for item in items])
    if isinstance(value, list):
        value = value[0] if len(value) == 1 else (', '.join(display_text(item) for item in value) if value else None)
    if kind == 'text':
        return None if value is None else display_text(value)
    if kind == 'checkbox':
        if isinstance(value, bool):
            return value
        return display_text(value).strip().lower() in ('true', 'yes', '1', 'on', 'x')
    if kind == 'number':
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            return value
        try:
            return parse_input('number', display_text(value))
        except ValueError:
            return None
    if kind == 'date':
        if isinstance(value, datetime):
            return value.date()
        if isinstance(value, date):
            return value
    if kind == 'datetime':
        if isinstance(value, datetime):
            return value
        if isinstance(value, date):
            return datetime(value.year, value.month, value.day)
    if kind in ('date', 'datetime'):
        try:
            return _parse_date(display_text(value), kind)
        except ValueError:
            return None
    return value


# -- Document edits ---------------------------------------------------------------------------------------------------

def rename_property(text, name, new_name):
    """Rename one key in place; its value lines and comments remain unchanged."""
    new_name = new_name.strip()
    if not new_name or any(char in new_name for char in '\r\n'):
        raise ValueError('Enter a nonempty single-line property name.')
    if new_name == name:
        return text
    parts = split_frontmatter(text)
    lines, records = _records(parts)
    if any(record.name == new_name for record in records):
        raise ValueError(f'A property named {new_name} already exists.')
    record = next((record for record in records if record.name == name), None)
    if record is None:
        raise ValueError(f'There is no property named {name}.')
    line = lines[record.start]
    match = re.match(r'((?:"(?:[^"\\]|\\.)*"|\'(?:[^\']|\'\')*\'|[^:#]+)):', line)
    lines[record.start] = _key(new_name) + line[match.end(1):]
    opening, *_, closing = _lines(parts.prefix)
    return opening + ''.join(lines) + closing + parts.body


def set_property(text, name, value):
    return replace_property(text, name, value)


def change_type(text, name, kind, types=None):
    """Convert one property's value to ``kind`` and record the assignment."""
    if kind not in TYPE_LABELS or kind == YAML_TYPE:
        raise ValueError(f'Unknown property type: {kind}')
    data = parse_properties(split_frontmatter(text))
    if name not in data:
        raise ValueError(f'There is no property named {name}.')
    if isinstance(data[name], RawYAML) or infer_type(name, data[name]) == YAML_TYPE:
        raise ValueError('This complex value is kept as raw YAML. Edit it with Edit YAML or Source mode.')
    updated = replace_property(text, name, convert_value(data[name], kind))
    if types is not None:
        types.assign(name, kind)
    return updated


def add_property(text, name, kind='text', types=None):
    name = name.strip()
    if not name or any(char in name for char in '\r\n'):
        raise ValueError('Enter a nonempty single-line property name.')
    parts = split_frontmatter(text)
    if parts.present and name in parse_properties(parts):
        raise ValueError(f'A property named {name} already exists.')
    if kind not in TYPE_LABELS or kind == YAML_TYPE:
        raise ValueError(f'Unknown property type: {kind}')
    empty = [] if kind in LIST_TYPES else False if kind == 'checkbox' else None
    updated = replace_property(text, name, empty)
    if types is not None and (types.get(name) or infer_type(name, empty)) != kind:
        types.assign(name, kind)
    return updated


def apply_edit(text, edit, types=None):
    """Apply one UI edit described by a JSON-compatible mapping.

    ``{"op": "set", "name", "kind", "value"}`` (value: text, bool or list),
    ``{"op": "add", "name", "kind"}``, ``{"op": "rename", "name", "to"}``,
    ``{"op": "type", "name", "kind"}``, ``{"op": "remove", "name"}``.
    """
    if not isinstance(edit, dict) or not isinstance(edit.get('name'), str):
        raise ValueError('Unsupported property edit.')
    op, name = edit.get('op'), edit['name']
    if op == 'set':
        kind = edit.get('kind')
        if kind not in TYPE_LABELS or kind == YAML_TYPE:
            raise ValueError('Edit complex YAML values with Edit YAML or Source mode.')
        return replace_property(text, name, parse_input(kind, edit.get('value')))
    if op == 'add':
        return add_property(text, name, edit.get('kind') or 'text', types)
    if op == 'rename':
        return rename_property(text, name, str(edit.get('to') or ''))
    if op == 'type':
        return change_type(text, name, edit.get('kind'), types)
    if op == 'remove':
        return replace_property(text, name, remove=True)
    raise ValueError('Unsupported property edit.')


# -- Links inside values ----------------------------------------------------------------------------------------------

def link_target(target, heading=''):
    """URL-encoded relative target for ``[[target#heading]]``, as wiki links use."""
    path = target.strip()
    if path and not urlsplit(path).scheme and not PurePosixPath(path).suffix:
        path += '.md'
    fragment = ''
    if heading:
        fragment = '#' + quote(re.sub(r'[^\w\- ]', '', heading.lstrip('#').lower()).replace(' ', '-'), safe='%-')
    return quote(path, safe='/:@%?=&+') + fragment


def value_segments(text):
    """Split display text into ``(label, target)``; target is None for plain text.

    Wiki targets are relative document links; web URLs stay absolute.
    """
    segments, cursor = [], 0
    matches = sorted([*_WIKI.finditer(text), *_URL.finditer(text)], key=lambda match: match.start())
    for match in matches:
        if match.start() < cursor:
            continue
        if match.start() > cursor:
            segments.append((text[cursor:match.start()], None))
        if match.re is _WIKI:
            label = match[3] or (match[1] + (match[2] or '')).strip() or match[0]
            segments.append((label, link_target(match[1], match[2] or '') if match[1].strip() else None))
        else:
            segments.append((match[0], match[0]))
        cursor = match.end()
    if cursor < len(text):
        segments.append((text[cursor:], None))
    return segments
