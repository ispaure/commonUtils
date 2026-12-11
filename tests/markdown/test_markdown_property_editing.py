"""Typed property editing, vault types and the WebView panel."""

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
from datetime import date, datetime
import json
import unittest
from commonUtils.formats.markdown import split_frontmatter, parse_properties
from commonUtils.formats.markdown.property_editing import (PropertyTypes, apply_edit, assign_type, convert_value,
                                                           parse_input, property_rows, type_assignments,
                                                           value_segments)

NOTE = ('---\ntags:\n  - flight-simulator\n  - setup\nparent: "[[Aviation]]"\nmetascore: "83"\n'
        'Sex/Gender: Male\nrelease_date:\n---\nBody stays exact.  \n')
TYPES = json.dumps({'types': {'metascore': 'number', 'release_date': 'date', 'bogus': 'nope'}})


class PropertyEditingTests(unittest.TestCase):
    def data(self, text):
        return parse_properties(split_frontmatter(text))

    def test_rows_follow_vault_types_and_infer_the_rest(self):
        rows = {row.name: row for row in property_rows(NOTE, PropertyTypes(TYPES))}
        self.assertEqual(rows['tags'].kind, 'tags')
        self.assertEqual(rows['parent'].kind, 'text')
        self.assertEqual(rows['metascore'].kind, 'number')
        self.assertEqual(rows['release_date'].kind, 'date')
        self.assertEqual(rows['tags'].items, ['flight-simulator', 'setup'])
        self.assertEqual(type_assignments(TYPES), {'metascore': 'number', 'release_date': 'date'})

    def test_edits_patch_only_frontmatter_in_obsidian_style(self):
        text = apply_edit(NOTE, {'op': 'set', 'name': 'tags', 'kind': 'tags', 'value': ['setup', '#New Tag']})
        text = apply_edit(text, {'op': 'set', 'name': 'release_date', 'kind': 'date', 'value': '2022-08-19'})
        text = apply_edit(text, {'op': 'rename', 'name': 'Sex/Gender', 'to': 'gender'})
        text = apply_edit(text, {'op': 'add', 'name': 'Installed', 'kind': 'checkbox'})
        text = apply_edit(text, {'op': 'remove', 'name': 'metascore'})
        self.assertEqual(split_frontmatter(text).body, 'Body stays exact.  \n')
        self.assertIn('parent: "[[Aviation]]"\n', text)
        self.assertIn('gender: Male\n', text)
        self.assertIn('release_date: 2022-08-19\n', text)
        data = self.data(text)
        self.assertEqual(data['tags'], ['setup', 'New-Tag'])
        self.assertIs(data['Installed'], False)
        self.assertNotIn('metascore', data)
        empty = apply_edit(text, {'op': 'set', 'name': 'gender', 'kind': 'text', 'value': ''})
        self.assertIn('gender:\n', empty)
        with self.assertRaises(ValueError):
            apply_edit(text, {'op': 'rename', 'name': 'gender', 'to': 'tags'})
        with self.assertRaises(ValueError):
            apply_edit(text, {'op': 'add', 'name': 'tags', 'kind': 'text'})

    def test_type_change_converts_value_and_records_assignment(self):
        saved = []
        types = PropertyTypes(TYPES, save=lambda name, kind: saved.append((name, kind)) or assign_type(TYPES, name, kind))
        text = apply_edit(NOTE, {'op': 'type', 'name': 'Sex/Gender', 'kind': 'multitext'}, types)
        self.assertEqual(self.data(text)['Sex/Gender'], ['Male'])
        self.assertEqual(saved, [('Sex/Gender', 'multitext')])
        self.assertEqual(types.get('Sex/Gender'), 'multitext')
        self.assertEqual(type_assignments(types.text)['metascore'], 'number')
        session = PropertyTypes()
        text = apply_edit(NOTE, {'op': 'add', 'name': 'due', 'kind': 'date'}, session)
        self.assertEqual({row.name: row.kind for row in property_rows(text, session)}['due'], 'date')

    def test_conversions_and_input_validation(self):
        self.assertEqual(convert_value('83', 'number'), 83)
        self.assertEqual(convert_value(['a', 'b'], 'text'), 'a, b')
        self.assertEqual(convert_value('yes', 'checkbox'), True)
        self.assertEqual(convert_value(datetime(2026, 1, 2, 3, 4), 'date'), date(2026, 1, 2))
        self.assertEqual(convert_value(date(2026, 1, 2), 'datetime'), datetime(2026, 1, 2))
        self.assertIsNone(convert_value('not a date', 'date'))
        self.assertEqual(parse_input('datetime', '2026-12-11T10:30'), datetime(2026, 12, 11, 10, 30))
        self.assertIsNone(parse_input('number', ' '))
        for kind, text in (('number', 'abc'), ('date', '2026-13-40'), ('checkbox', 'maybe')):
            with self.subTest(kind=kind), self.assertRaises(ValueError):
                parse_input(kind, text)

    def test_value_links(self):
        self.assertEqual(value_segments('[[Aviation]]'), [('Aviation', 'Aviation.md')])
        self.assertEqual(value_segments('See [[Flight Sim|sim]] or https://x.org/a'),
                         [('See ', None), ('sim', 'Flight%20Sim.md'), (' or ', None),
                          ('https://x.org/a', 'https://x.org/a')])

    def test_assign_type_preserves_other_keys(self):
        text = json.dumps({'types': {'a': 'text'}, 'other': 1})
        updated = json.loads(assign_type(text, 'b', 'date'))
        self.assertEqual(updated, {'types': {'a': 'text', 'b': 'date'}, 'other': 1})
        with self.assertRaises(ValueError):
            assign_type(text, 'b', 'yaml')


class PropertyPanelHtmlTests(unittest.TestCase):
    def test_reading_panel_is_script_free_and_escaped(self):
        from commonUtils.ui.native.markdown_properties import properties_html
        html = properties_html('---\ntitle: "<b>x</b>"\nparent: "[[Home]]"\n---\n', links=True)
        self.assertIn('&lt;b&gt;x&lt;/b&gt;', html)
        self.assertIn('href="Home.md"', html)
        self.assertNotIn('<script', html)
        self.assertNotIn('<input', html)
        self.assertEqual(properties_html('No frontmatter'), '')

    def test_editable_panel_has_typed_controls(self):
        from commonUtils.ui.native.markdown_properties import properties_html
        html = properties_html(NOTE, PropertyTypes(TYPES), editable=True)
        self.assertIn('data-action="remove-item"', html)
        self.assertIn('type="date"', html)
        self.assertIn('inputmode="decimal"', html)
        self.assertIn('data-action="add"', html)
        self.assertIn('Add property', properties_html('Body', editable=True))
        broken = properties_html('---\ntitle: x\n', editable=True)
        self.assertIn('Source mode', broken)
        self.assertNotIn('data-action="add"', broken)


if __name__ == '__main__':
    unittest.main()
