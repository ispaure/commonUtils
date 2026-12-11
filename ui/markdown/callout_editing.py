"""Callout round-trip for formatted editing through Qt's Markdown import/export.

Qt's writer separates quoted paragraphs with unquoted blank lines, which splits
one callout into several quotes, and it escapes the ``[!type]`` marker. The
formatted editor therefore receives each callout's type as an internal badge
link followed by its title as ordinary inline Markdown (so wiki links and other
bracketed syntax keep working), and its end as a zero-width link; :func:`restore_callouts` rebuilds the exact
callout syntax from Qt's export. Only top-level callouts whose bodies are
paragraphs are supported; anything else stays in Source mode.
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

import re

from .extensions import CALLOUT, FENCE, QUOTE_PREFIX

HEADER_SCHEME = 'callout-edit'
END_SCHEME = 'callout-edit-end'
END = f'[​]({END_SCHEME}:0)'
HEADER = re.compile(r'^> \[(?P<badge>[^\]]*)\]\(' + HEADER_SCHEME
                    + r':(?P<kind>[\w-]+)/(?P<fold>[0+-])/(?P<gap>[gn])\)[ \t]*(?P<title>.*?)[ \t]*$')
# Block structures Qt does not write back inside a quote without damage.
# Headings and thematic breaks lose their quote depth on export.
UNSUPPORTED_BODY = re.compile(r'^\s*(?:[-*+][ \t]|\d+[.)][ \t]|\||>|#{1,6}(?:[ \t]|$)'
                              r'|[=-]+[ \t]*$|([*_-])(?:[ \t]*\1){2,}[ \t]*$)')


def has_callouts(body):
    return any(CALLOUT.match(line) for line in body.splitlines())


def editable_callouts(body):
    """Return Markdown for Qt import, or None when a callout cannot round-trip."""
    return _prepare(body)[0]


def blocking_lines(body):
    """Return the (first, last) body line range that prevents editing, or None."""
    return _prepare(body)[1]


def _block_end(lines, start):
    end = start
    while end + 1 < len(lines) and QUOTE_PREFIX.match(lines[end + 1]):
        end += 1
    return end


def _prepare(body):
    lines = body.splitlines()
    if HEADER_SCHEME in body:
        index = next(i for i, line in enumerate(lines) if HEADER_SCHEME in line)
        return None, (index, index)
    result, fence, inside, header = [], None, False, 0
    for number, line in enumerate(lines):
        quote = QUOTE_PREFIX.match(line)
        depth = quote[0].count('>') if quote else 0
        content = line[quote.end():] if quote else line
        if fence:
            result.append(line)
            match = FENCE.match(line)
            if match and match[1][0] == fence[0] and len(match[1]) >= len(fence) and not match[2].strip():
                fence = None
            continue
        if inside:
            if depth == 0:
                if line.strip():
                    return None, (header, number)  # Lazy continuation lines are ambiguous.
                result.extend(['', END, ''])
                inside = False
                continue
            if depth > 1 or CALLOUT.match(line) or FENCE.match(content) or UNSUPPORTED_BODY.match(content):
                return None, (header, _block_end(lines, number))
            result.append(line)
            continue
        match = CALLOUT.match(line)
        if match:
            if depth > 1:
                return None, (number, _block_end(lines, number))
            header = number
            badge = match['kind'].replace('-', ' ').title()
            title = f" {match['title']}" if match['title'] else ''
            # Remember an authored blank quote line under the header.
            gap = 'g' if number + 1 < len(lines) and re.fullmatch(r' {0,3}>[ \t]*', lines[number + 1]) else 'n'
            spec = f"{match['kind']}/{match['fold'] or '0'}/{gap}"
            result.extend([f"> [{badge}]({HEADER_SCHEME}:{spec}){title}", '>'])
            inside = True
            continue
        if depth == 0 and FENCE.match(line):
            fence = FENCE.match(line)[1]
        result.append(line)
    if inside:
        result.extend(['', END])
    return '\n'.join(result) + '\n', None


def restore_callouts(markdown):
    """Rebuild callout syntax in Qt's exported Markdown."""
    if HEADER_SCHEME not in markdown:
        return markdown
    result, body = [], None

    def close(separate=False):
        while body and body[-1] == '>':
            body.pop()
        result.extend(body)
        if separate:
            result.append('')

    for line in markdown.splitlines():
        if END_SCHEME in line:
            line = line.replace(END, '').strip()
            if body is not None:
                close(separate=bool(line))
                body = None
            if line:
                result.append(line)
            continue
        header = HEADER.match(line)
        if header:
            if body is not None:
                close(separate=True)
            fold = '' if header['fold'] == '0' else header['fold']
            title = f" {header['title']}" if header['title'] else ''
            body = [f"> [!{header['kind']}]{fold}{title}"] + (['>'] if header['gap'] == 'g' else [])
            continue
        if body is not None:
            if line.strip() in ('', '>'):
                if body[-1] != '>' and not body[-1].startswith('> [!'):
                    body.append('>')
                continue
            if not line.startswith('>'):
                close(separate=True)
                body = None
                result.append(line)
                continue
            body.append(line)
            continue
        result.append(line)
    if body is not None:
        close()
    while len(result) > 1 and not result[-1] and not result[-2]:
        result.pop()
    return '\n'.join(result).rstrip('\n') + '\n'
