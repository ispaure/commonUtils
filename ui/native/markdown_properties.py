"""Properties panel for native WebView Markdown hosts.

``properties_html`` renders frontmatter as typed rows. Reading views use the
read-only, script-free form; editors pass ``editable=True`` and include
``PROPERTIES_SCRIPT``, which reports structured edits through
``window.markdownPropertyEdits(edits)`` and link taps through
``window.markdownPropertyOpen(target)``. The host applies edits with
:func:`commonUtils.formats.markdown.property_editing.apply_edit`.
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

from datetime import datetime
from html import escape
import json

from ...formats.markdown.properties import split_frontmatter
from ...formats.markdown.property_editing import (PROPERTY_TYPES, LIST_TYPES, YAML_TYPE,
                                                  property_rows, value_segments)
from ..appearance.formatting_glyphs import formatting_svg


def _attr(text):
    return escape(str(text), quote=True)


def _linked(text, links):
    parts = []
    for label, target in value_segments(text):
        if target is None or not links:
            parts.append(escape(label))
        else:
            parts.append(f'<a href="{_attr(target)}" data-property-link="{_attr(target)}">{escape(label)}</a>')
    return ''.join(parts)


def _value_html(row, editable, links):
    kind = row.kind
    if kind in LIST_TYPES:
        pills = []
        for index, item in enumerate(row.items):
            remove = (f'<button type="button" class="md-pill-remove" data-action="remove-item" data-index="{index}" '
                      f'aria-label="Remove {_attr(item)}">×</button>') if editable else ''
            label = escape(item) if kind == 'tags' else _linked(item, links)
            pills.append(f'<span class="md-pill{" md-tag" if kind == "tags" else ""}">'
                         f'<span class="md-pill-label">{label}</span>{remove}</span>')
        add = ''
        if editable:
            add = (f'<input class="md-prop-add" type="text" enterkeyhint="done" autocomplete="off" '
                   f'autocapitalize="none" aria-label="Add to {_attr(row.name)}" '
                   f'placeholder="{"Empty" if not row.items else ""}">')
        elif not row.items:
            add = '<span class="md-prop-empty">Empty</span>'
        items = _attr(json.dumps(row.items, ensure_ascii=False))
        return f'<div class="md-prop-value md-prop-list" data-items="{items}">' + ''.join(pills) + add + '</div>'
    if kind == 'checkbox':
        checked = ' checked' if row.value else ''
        disabled = '' if editable else ' disabled'
        return (f'<div class="md-prop-value"><input type="checkbox" class="md-prop-check" '
                f'aria-label="{_attr(row.name)}"{checked}{disabled}></div>')
    if kind == YAML_TYPE:
        return f'<div class="md-prop-value"><pre class="md-prop-yaml">{escape(row.text.rstrip())}</pre></div>'
    text = row.text
    linked = links and any(target for _, target in value_segments(text))
    display = ''
    if linked or not editable:
        shown = _linked(text, links) if text else '<span class="md-prop-empty">Empty</span>'
        display = f'<span class="md-prop-display">{shown}</span>'
    if not editable:
        return f'<div class="md-prop-value">{display}</div>'
    if kind == 'date':
        field = f'<input class="md-prop-input" type="date" value="{_attr(text[:10])}"'
    elif kind == 'datetime':
        value = text
        if row.value is not None and isinstance(row.value, datetime):
            value = row.value.replace(tzinfo=None).isoformat(timespec='minutes')
        field = f'<input class="md-prop-input" type="datetime-local" value="{_attr(value)}"'
    elif kind == 'number':
        field = f'<input class="md-prop-input" type="text" inputmode="decimal" value="{_attr(text)}" placeholder="Empty"'
    else:
        field = (f'<input class="md-prop-input" type="text" value="{_attr(text)}" placeholder="Empty" '
                 'autocomplete="off" enterkeyhint="done"')
    hidden = ' hidden' if linked else ''
    return (f'<div class="md-prop-value">{display}{field} data-original="{_attr(text)}" '
            f'aria-label="{_attr(row.name)}"{hidden}></div>')


def properties_html(text, types=None, *, editable=False, links=True):
    """Render the panel; empty when there is nothing to show in a read-only view."""
    parts = split_frontmatter(text)
    error = ''
    if parts.present and not parts.complete:
        error, rows, editable = 'Missing closing --- for YAML properties. Repair it in Source mode.', [], False
    else:
        try:
            rows = property_rows(text, types)
        except ValueError as problem:
            rows, error, editable = [], str(problem), False
    if not rows and not error:
        # Nothing while reading; a quiet starting point while editing.
        return ('<div class="md-properties md-prop-start"><button type="button" class="md-prop-add-property" '
                'data-action="add">+ Add property</button></div>') if editable else ''
    body = []
    for row in rows:
        icon = formatting_svg('property_' + row.kind, size=18)
        if editable:
            icon = (f'<button type="button" class="md-prop-icon" data-action="menu" '
                    f'aria-label="{_attr(row.name)} property options ({row.label})">{icon}</button>')
        else:
            icon = f'<span class="md-prop-icon" title="{row.label}">{icon}</span>'
        body.append(f'<div class="md-prop" data-name="{_attr(row.name)}" data-kind="{row.kind}">{icon}'
                    f'<span class="md-prop-name">{escape(row.name)}</span>{_value_html(row, editable, links)}</div>')
    if error:
        body.append(f'<p class="md-prop-error" role="alert">{escape(error)}</p>')
    if editable:
        body.append('<button type="button" class="md-prop-add-property" data-action="add">+ Add property</button>')
    names = _attr(json.dumps(sorted(getattr(types, 'assigned', {}) or {}), ensure_ascii=False))
    return (f'<details class="md-properties" open data-known="{names}"><summary>Properties</summary>'
            f'<div class="md-prop-rows">' + ''.join(body) + '</div></details>')


def property_dialog_html():
    """Shared add/edit dialog for the editable panel."""
    options = ''.join(f'<option value="{key}">{label}</option>' for key, label in PROPERTY_TYPES)
    return ('<dialog id="md-prop-dialog" aria-labelledby="md-prop-title"><h2 id="md-prop-title">Property</h2>'
            '<div class="link-fields"><label for="md-prop-name">Name</label>'
            '<input id="md-prop-name" type="text" autocomplete="off" autocapitalize="none" spellcheck="false" '
            'list="md-prop-known">'
            '<datalist id="md-prop-known"></datalist>'
            '<label for="md-prop-type">Type</label><select id="md-prop-type">' + options + '</select>'
            '<p id="md-prop-error" role="alert"></p></div><div class="dialog-actions">'
            '<button type="button" id="md-prop-remove">Remove</button>'
            '<button type="button" id="md-prop-cancel">Cancel</button>'
            '<button type="button" id="md-prop-save">Save</button></div></dialog>')


PROPERTIES_CSS = '''
.md-properties { margin: 0 0 1.2em; padding-bottom: .6em; border-bottom: 1px solid color-mix(in srgb, currentColor 14%, transparent); }
details.md-properties > summary { display: flex; justify-content: flex-start; align-items: center; gap: 6px; width: auto; min-height: 36px; margin: 0; border: 0; border-radius: 0; background: none; color: inherit; font-size: 1.05em; font-weight: 600; cursor: pointer; padding: 0 0 .3em; list-style: none; }
details.md-properties > summary::-webkit-details-marker { display: none; }
details.md-properties > summary::before { content: ''; width: .45em; height: .45em; margin: 0 .25em 0 .1em; border: solid currentColor; border-width: 0 2px 2px 0; transform: rotate(45deg) translateY(-.15em); opacity: .6; }
details.md-properties:not([open]) > summary::before { transform: rotate(-45deg); }
.md-prop { display: grid; grid-template-columns: 26px minmax(6.5em, 34%) 1fr; align-items: start; gap: 6px; min-height: 36px; padding: 2px 0; }
.md-prop-icon { display: inline-flex; align-items: center; justify-content: center; width: 26px; height: 32px; padding: 0; border: 0; background: none; color: color-mix(in srgb, currentColor 65%, transparent); }
.md-prop-name { padding-top: 6px; overflow-wrap: anywhere; color: color-mix(in srgb, currentColor 80%, transparent); }
.md-prop-value { min-width: 0; display: flex; flex-wrap: wrap; gap: 6px; align-items: center; min-height: 32px; }
.md-prop-input { flex: 1; min-width: 5em; }
.md-prop-add { flex: 1 1 3em; min-width: 3em; max-width: 100%; }
.md-properties .md-prop-input, .md-properties .md-prop-add { min-height: 32px; font: inherit; border: 0; border-radius: 6px; padding: 5px 6px; background: transparent; color: inherit; }
.md-prop-input:focus, .md-prop-add:focus { outline: none; background: color-mix(in srgb, currentColor 7%, transparent); }
.md-prop-display { padding: 5px 0; overflow-wrap: anywhere; }
.md-prop-empty { color: color-mix(in srgb, currentColor 45%, transparent); }
.md-prop-check { width: 22px; height: 22px; margin: 5px 0; }
.md-prop-yaml { margin: 0; padding: 6px; font-size: .85em; white-space: pre-wrap; border: 0; }
.md-prop-value > .md-prop-display, .md-prop-value > .md-prop-yaml, .md-prop-list {
    min-width: 0; max-width: 100%; max-height: min(8em, 35vh); overflow: auto; align-content: flex-start;
}
.md-pill, .md-pill-label { min-width: 0; max-width: 100%; overflow-wrap: anywhere; }
.md-pill { display: inline-flex; align-items: center; gap: 2px; padding: 2px 4px 2px 10px; border-radius: 999px; background: color-mix(in srgb, currentColor 9%, transparent); line-height: 1.5; }
.md-pill.md-tag { color: var(--accent, LinkText); background: color-mix(in srgb, var(--accent, LinkText) 14%, transparent); }
.md-properties:not(:has(.md-pill-remove)) .md-pill { padding-right: 10px; }
.md-properties .md-pill-remove { border: 0; border-radius: 999px; background: none; color: inherit; font-size: 1.1em; min-width: 28px; min-height: 28px; height: 28px; padding: 0; }
.md-properties .md-prop-add-property { margin-top: 4px; border: 0; background: none; color: color-mix(in srgb, currentColor 70%, transparent); font: inherit; padding: 8px 4px; min-height: 40px; }
.md-prop-start { border: 0; margin: 0 0 .2em; padding: 0; }
.md-properties.md-prop-start .md-prop-add-property { font-size: .8em; min-height: 32px; padding: 4px 0; opacity: .7; }
.md-prop-error { color: #c0392b; margin: .4em 0; }
#md-prop-dialog select { display: block; width: 100%; font-size: 16px; border: 1px solid var(--border, GrayText); border-radius: 8px; padding: 8px; background: var(--surface, Canvas); color: inherit; }
'''


# Edits are sent as one list so a rename plus a type change apply together.
PROPERTIES_SCRIPT = r'''
(function () {
const panelHost = () => document.querySelector('[data-properties-panel]');
const send = edits => window.markdownPropertyEdits && window.markdownPropertyEdits(edits);
const dialog = document.getElementById('md-prop-dialog');
let dialogTarget = null;
function rowOf(node) { return node.closest('.md-prop'); }
function commitInput(input) {
    const row = rowOf(input);
    if (!row || input.value === input.dataset.original) return;
    input.dataset.original = input.value;
    send([{op: 'set', name: row.dataset.name, kind: row.dataset.kind, value: input.value}]);
}
function listItems(row) { return JSON.parse(row.querySelector('.md-prop-list').dataset.items || '[]'); }
function appendItem(input) {
    const row = rowOf(input), text = input.value.trim();
    if (!row || !text) return;
    input.value = '';
    const additions = row.dataset.kind === 'tags' ? text.split(',').map(part => part.trim()).filter(Boolean) : [text];
    send([{op: 'set', name: row.dataset.name, kind: row.dataset.kind, value: listItems(row).concat(additions)}]);
}
function openDialog(row) {
    dialogTarget = row ? {name: row.dataset.name, kind: row.dataset.kind} : null;
    const panel = panelHost().querySelector('.md-properties');
    const known = JSON.parse(panel?.dataset.known || '[]');
    document.getElementById('md-prop-known').innerHTML = '';
    for (const name of known) {
        const option = document.createElement('option'); option.value = name;
        document.getElementById('md-prop-known').append(option);
    }
    document.getElementById('md-prop-title').textContent = row ? 'Edit property' : 'Add property';
    document.getElementById('md-prop-name').value = row ? row.dataset.name : '';
    const type = document.getElementById('md-prop-type');
    type.value = row && row.dataset.kind !== 'yaml' ? row.dataset.kind : 'text';
    type.disabled = !!row && row.dataset.kind === 'yaml';
    document.getElementById('md-prop-remove').hidden = !row;
    document.getElementById('md-prop-error').textContent = '';
    dialog.showModal();
    if (!row) document.getElementById('md-prop-name').focus();
}
function saveDialog() {
    const name = document.getElementById('md-prop-name').value.trim();
    const kind = document.getElementById('md-prop-type').value;
    if (!name) { document.getElementById('md-prop-error').textContent = 'Enter a property name.'; return; }
    const edits = [];
    if (!dialogTarget) edits.push({op: 'add', name, kind});
    else {
        if (name !== dialogTarget.name) edits.push({op: 'rename', name: dialogTarget.name, to: name});
        if (dialogTarget.kind !== 'yaml' && kind !== dialogTarget.kind) edits.push({op: 'type', name, kind});
    }
    dialog.close();
    if (edits.length) send(edits);
}
document.getElementById('md-prop-save').addEventListener('click', saveDialog);
document.getElementById('md-prop-cancel').addEventListener('click', () => dialog.close());
document.getElementById('md-prop-remove').addEventListener('click', () => {
    if (dialogTarget) send([{op: 'remove', name: dialogTarget.name}]);
    dialog.close();
});
document.getElementById('md-prop-name').addEventListener('keydown', event => {
    if (event.key === 'Enter') { event.preventDefault(); saveDialog(); }
});
function bind(host) {
    // The panel is outside Markdown editing: keep its input away from body handlers.
    for (const type of ['input', 'beforeinput', 'keydown', 'keyup', 'paste', 'focusin', 'focusout',
                        'compositionstart', 'compositionend'])
        host.addEventListener(type, event => event.stopPropagation());
    host.addEventListener('click', event => {
        const link = event.target.closest('[data-property-link]');
        if (link) {
            event.preventDefault();
            window.markdownPropertyOpen && window.markdownPropertyOpen(link.dataset.propertyLink);
            return;
        }
        const action = event.target.closest('[data-action]');
        if (action) {
            const row = rowOf(action);
            if (action.dataset.action === 'menu') openDialog(row);
            else if (action.dataset.action === 'add') openDialog(null);
            else if (action.dataset.action === 'remove-item') {
                const items = listItems(row); items.splice(Number(action.dataset.index), 1);
                send([{op: 'set', name: row.dataset.name, kind: row.dataset.kind, value: items}]);
            }
            return;
        }
        const display = event.target.closest('.md-prop-display');
        const input = display && display.parentElement.querySelector('.md-prop-input');
        if (input) { display.hidden = true; input.hidden = false; input.focus(); }
    });
    host.addEventListener('change', event => {
        const target = event.target;
        if (target.classList.contains('md-prop-check')) {
            const row = rowOf(target);
            send([{op: 'set', name: row.dataset.name, kind: 'checkbox', value: target.checked}]);
        } else if (target.classList.contains('md-prop-input')) commitInput(target);
        else if (target.classList.contains('md-prop-add')) appendItem(target);
    });
    host.addEventListener('keydown', event => {
        if (event.key !== 'Enter') return;
        if (event.target.classList.contains('md-prop-add')) { event.preventDefault(); appendItem(event.target); }
        else if (event.target.classList.contains('md-prop-input')) { event.preventDefault(); event.target.blur(); }
    });
    host.addEventListener('focusout', event => {
        if (event.target.classList?.contains('md-prop-input')) commitInput(event.target);
    });
}
const host = panelHost();
if (host) bind(host);
// Native code replaces the rows after applying an edit; keep the fold state.
window.markdownProperties = (html, error) => {
    const current = panelHost();
    if (!current) return;
    const open = current.querySelector('.md-properties')?.open ?? true;
    if (html !== null) current.innerHTML = html;
    const panel = current.querySelector('.md-properties');
    if (panel) panel.open = open;
    if (error) {
        let message = current.querySelector('.md-prop-error');
        if (!message) {
            message = document.createElement('p'); message.className = 'md-prop-error'; message.setAttribute('role', 'alert');
            (current.querySelector('.md-prop-rows') || current).prepend(message);
        }
        message.textContent = error;
    }
};
})();
'''
