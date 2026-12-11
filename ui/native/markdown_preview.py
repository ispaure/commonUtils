"""Bounded offline Markdown, with escaped HTML and no external resources."""

# ----------------------------------------------------------------------------------------------------------------------
# AUTHORSHIP INFORMATION - THIS FILE BELONGS TO MARC-ANDRE VOYER HELPER FUNCTIONS CODEBASE

__author__ = 'Marc-André Voyer'
__copyright__ = 'Copyright (C) 2020-2026, Marc-André Voyer'
__license__ = "MIT License"
__maintainer__ = 'Marc-André Voyer'
__email__ = 'marcandre.voyer@gmail.com'
__status__ = 'Production'

# ----------------------------------------------------------------------------------------------------------------------

import base64
from dataclasses import dataclass
from html import escape
import re
from urllib.parse import quote, urlsplit

from markdown_it.token import Token
from ..appearance.markdown_colors import CALLOUT_COLORS
from ...formats.markdown.callouts import MARKER, callout_kind_title
from ...formats.markdown.images import image_size, wiki_image as wiki_image
from ...formats.markdown.properties import split_frontmatter
from ...formats.markdown.tokens import HIDDEN_FENCES, TASK, code_language, markdown_parser
from ...formats.markdown.image_sources import image_failure_reason

@dataclass(frozen=True)
class MarkdownPreviewLimits:
    """Caller-owned bounds; defaults retain the small-preview contract."""
    source_bytes: int = 1024 * 1024
    html_bytes: int = 24 * 1024 * 1024
    image_html_bytes: int = 22 * 1024 * 1024
    lazy_images: bool = False

    def __post_init__(self):
        for value in (self.source_bytes, self.html_bytes, self.image_html_bytes):
            if type(value) is not int or value <= 0:
                raise ValueError('Markdown preview byte limits must be positive integers.')


DEFAULT_LIMITS = MarkdownPreviewLimits()


@dataclass(frozen=True)
class VideoPlaceholder:
    """A host-owned video control whose source will be supplied on demand."""
    key: str


def embedded_image(target, alt, image_source=None, *, lazy=False):
    """Render host-supplied raster bytes; never fetch a URL or open a path here."""
    reason = ''
    if image_source is not None:
        reason = 'Image not found, unsupported, or outside the allowed folder.'
        try:
            image = image_source(target)
            if image is not None:
                mime, data = image
                if mime.startswith('video/') and isinstance(data, (str, VideoPlaceholder)):
                    if isinstance(data, VideoPlaceholder):
                        source = ' data-video-key="' + escape(data.key, quote=True) + '"'
                    else:
                        url = urlsplit(data)
                        if url.scheme != 'http' or url.hostname != '127.0.0.1' or not url.port or url.username or url.password:
                            raise ValueError('Invalid embedded video transport.')
                        source = ' src="' + escape(data, quote=True) + '"'
                    caption, width, height = image_size(alt)
                    dimensions = f' width="{width}"' if width else ''
                    if height:
                        dimensions += f' height="{height}"'
                    return ('<video controls playsinline preload="none" aria-label="' + escape(caption, quote=True)
                            + '"' + source + dimensions
                            + ' style="max-width:100%;height:auto">' + escape(caption) + '</video>')
                if mime not in {'image/png', 'image/jpeg', 'image/webp', 'image/gif'} or not isinstance(data, bytes) or len(data) > 8 * 1024 * 1024:
                    raise ValueError('Invalid embedded image.')
                caption, width, height = image_size(alt)
                style = 'max-width:100%;height:auto'
                dimensions = ''
                if width is not None:
                    dimensions = f' width="{width}"'
                    style += f';width:{width}px'
                    if height is not None:
                        dimensions += f' height="{height}"'
                        style += f';aspect-ratio:{width}/{height}'
                style += ';vertical-align:middle'
                encoded = base64.b64encode(data).decode('ascii')
                loading = ' loading="lazy" decoding="async"' if lazy else ''
                return f'<img src="data:{mime};base64,{encoded}" alt="{escape(caption, quote=True)}"{dimensions}{loading} style="{style}">'
        except (OSError, ValueError) as error:
            reason = image_failure_reason(error)
    label = alt + (' — Image unavailable: ' + reason if reason else '')
    return '<span class="image-alt">' + escape(label) + '</span>'


def _render_callouts(state):
    """Promote a quote's first paragraph marker before parsing its inlines."""
    tokens = state.tokens
    result = []
    quotes = []
    start = 0
    for index, token in enumerate(tokens):
        if token.type == 'blockquote_close':
            token.tag = quotes.pop()
        if token.type != 'blockquote_open':
            continue
        quotes.append(token.tag)
        if tokens[index + 1].type != 'paragraph_open':
            continue
        inline = tokens[index + 2]
        line, _, body = inline.content.partition('\n')
        match = MARKER.fullmatch(line)
        if not match:
            continue

        kind, title = callout_kind_title(match)
        color = CALLOUT_COLORS.get(kind, CALLOUT_COLORS['note'])
        fold = match['fold']
        title_tag = 'summary' if fold else 'p'
        if fold:
            token.tag = quotes[-1] = 'details'
        if fold == '+':
            token.attrSet('open', '')
        token.attrSet('class', 'markdown-callout')
        token.attrSet('style', f'--callout-accent:{color}')
        title_open = Token('callout_title_open', title_tag, 1, block=True)
        title_open.attrSet('class', 'markdown-callout-title')
        result.extend(tokens[start:index + 1])
        result.extend((title_open, Token('inline', '', 0, content=title, children=[]),
                       Token('callout_title_close', title_tag, -1, block=True)))
        if body:
            inline.content = body
            start = index + 1
        else:
            start = index + 4
    result.extend(tokens[start:])
    state.tokens = result


def markdown_body(text, *, local_links=False, image_source=None, limits=None, callouts=False, properties=False,
                  property_types=None):
    """Render CommonMark with tables/strikethrough and opt-in local wiki links.

    HTML is escaped and external links remain inert. Images show alt text unless
    the host supplies an image_source callback returning (MIME type, bytes).
    The pure-Python parser is shared by all native hosts, including chat.
    """
    limits = DEFAULT_LIMITS if limits is None else limits
    if len(text.encode('utf-8')) > limits.source_bytes:
        raise ValueError(f'Preview source exceeds the {limits.source_bytes / (1024 * 1024):g} MiB limit.')
    parser = markdown_parser(wiki_images=image_source is not None)
    if callouts:
        parser.core.ruler.after('block', 'markdown_callouts', _render_callouts)
    tokens = parser.parse(split_frontmatter(text.removeprefix('\ufeff')).body)
    headings = set()
    heading_counts = {}

    def prepare(items):
        links, tasks = [], []
        for index, token in enumerate(items):
            if token.type == 'list_item_open':
                tasks.append(token)
            elif token.type == 'list_item_close':
                tasks.pop()
            elif token.type == 'inline' and tasks and tasks[-1] is not None:
                task = TASK.match(token.content)
                if task and token.children and token.children[0].type == 'text':
                    tasks[-1].attrSet('data-speech-task', 'checked' if task[1].lower() == 'x' else 'unchecked')
                    # Keep the checkbox separate from visible item text and DOM offsets.
                    content = token.children[0].content
                    token.children[0].content = content[task.end():]
                    box = Token('task_checkbox', 'input', 0)
                    if task[1].lower() == 'x':
                        box.attrSet('checked', '')
                    token.children.insert(0, box)
                tasks[-1] = None
            elif token.type == 'heading_open':
                content = items[index + 1]
                title = ''.join(child.content for child in content.children or []
                                if child.type in ('text', 'code_inline', 'image'))
                slug = re.sub(r'[^\w\s-]', '', title).strip().lower()
                slug = re.sub(r'\s+', '-', slug)
                count = heading_counts.get(slug, 0)
                anchor = slug + (f'-{count}' if count else '')
                while anchor in headings:
                    count += 1
                    anchor = f'{slug}-{count}'
                heading_counts[slug] = count + 1
                headings.add(anchor)
                token.attrSet('id', anchor)
            elif token.type == 'link_open':
                target = token.attrGet('href') or ''
                try:
                    parsed = urlsplit(target)
                    allowed = (local_links and not parsed.scheme and not parsed.netloc
                               and not target.startswith(('/', '\\'))
                               and not any(ord(char) < 32 for char in target))
                except ValueError:
                    allowed = False
                links.append(bool(allowed))
                if not allowed:
                    token.tag = 'span'
                    token.attrs = {}
            elif token.type == 'link_close':
                if not links.pop():
                    token.tag = 'span'
            if token.children:
                prepare(token.children)
    prepare(tokens)

    image_bytes = 0
    def image(renderer, items, index, options, env):
        nonlocal image_bytes
        token = items[index]
        rendered = embedded_image(token.attrGet('src') or '', renderer.renderInlineAsText(token.children or [], options, env), image_source,
                                  lazy=limits.lazy_images)
        image_bytes += len(rendered)
        if image_bytes > limits.image_html_bytes:
            return '<span class="image-alt">' + escape(token.content + ' — Image unavailable: Images exceed the preview output budget.') + '</span>'
        return rendered

    def table_open(renderer, items, index, options, env):
        return '<div class="table-scroll" role="region" aria-label="Table" tabindex="0"><table>\n'

    def table_close(renderer, items, index, options, env):
        return '</table></div>\n'

    def fence(renderer, items, index, options, env):
        token = items[index]
        if code_language(token) in HIDDEN_FENCES:
            token.attrSet('data-speech-skip', '')
        return renderer.fence(items, index, options, env)

    def task_checkbox(renderer, items, index, options, env):
        checked = ' checked' if items[index].attrGet('checked') is not None else ''
        return '<input type="checkbox" disabled' + checked + '> '

    def footnote_reference(renderer, items, index, options, env):
        return '<sup class="footnote-ref">' + escape(items[index].content) + '</sup>'

    def math_source(renderer, items, index, options, env):
        token = items[index]
        return f'<{token.tag} class="math-source">{escape(token.content)}</{token.tag}>'

    def silent(renderer, items, index, options, env):
        return ''

    for name, rule in (('image', image),
                       ('fence', fence),
                       ('task_checkbox', task_checkbox),
                       ('footnote_reference', footnote_reference),
                       ('math_source', math_source),
                       ('hidden_comment', silent),
                       ('table_open', table_open), ('table_close', table_close)):
        parser.add_render_rule(name, rule)
    rendered = parser.renderer.render(tokens, parser.options, {})
    if properties:
        # Read-only, script-free Properties panel above the note.
        from .markdown_properties import properties_html
        try:
            rendered = properties_html(text.removeprefix('\ufeff'), property_types, links=local_links) + rendered
        except ValueError:
            pass
    return rendered


def markdown_preview(text, font_size=16, *, local_links=False, stylesheet="", image_source=None, limits=None, callouts=False,
                     properties=False, property_types=None):
    size = int(font_size)
    if not 12 <= size <= 32:
        raise ValueError('Invalid preview font size.')
    body = markdown_body(text, local_links=local_links, image_source=image_source, limits=limits, callouts=callouts,
                         properties=properties, property_types=property_types)
    if properties:
        from .markdown_properties import PROPERTIES_CSS
        stylesheet += PROPERTIES_CSS
    if callouts:
        stylesheet += (
            '.markdown-callout{margin:1em 0;padding:.45em .9em;border-left:3px solid var(--callout-accent);'
            'border-radius:4px;background:color-mix(in srgb,var(--callout-accent) 12%,transparent)}'
            '.markdown-callout-title{font-weight:bold;margin:.25em 0}'
            'summary.markdown-callout-title{cursor:pointer}'
        )
    policy = "default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'"
    if image_source is not None:
        policy += "; img-src data:; media-src http://127.0.0.1:*"
    result = ('<!doctype html><html><head><meta charset="utf-8">'
            f'<meta http-equiv="Content-Security-Policy" content="{policy}">'
            '<meta name="viewport" content="width=device-width, initial-scale=1">'
            f'<style>:root{{color-scheme:light dark;--surface:Canvas;--text:CanvasText}}{stylesheet}body{{background:var(--surface);color:var(--text);font: {size}px/1.6 system-ui;margin:16px;overflow-wrap:anywhere}}'
            'h1,h2,h3,h4,h5,h6{line-height:1.25;margin:1.4em 0 .6em}h1{font-size:1.8em}h2{font-size:1.45em}h3{font-size:1.2em}'
            'body>:first-child{margin-top:0}p{margin:.65em 0}ul,ol{padding-left:1.5em;margin:.6em 0}li>p{margin:.25em 0}li>ul,li>ol{margin:.25em 0}'
            'a{color:var(--accent,LinkText);text-decoration:underline}blockquote{margin:1em 0;padding:.1em 1em;border-left:3px solid GrayText}'
            'hr{border:0;border-top:1px solid GrayText;margin:1.4em 0}pre{white-space:pre;overflow-x:auto;padding:.8em;border:1px solid GrayText;border-radius:8px}'
            'code{font-family:monospace}p code,li code,td code{background:color-mix(in srgb,currentColor 8%,transparent);padding:.1em .25em;border-radius:4px}'
            '.table-scroll{max-width:100%;overflow-x:auto;margin:1em 0}table{border-collapse:collapse;width:100%;font-size:.95em}'
            'th,td{border:1px solid GrayText;padding:.55em .7em;min-width:6em;vertical-align:top}th{font-weight:600;background:color-mix(in srgb,currentColor 8%,transparent)}'
            '</style></head><body>' + body + '</body></html>')
    limit = limits.html_bytes if limits is not None else (24 if image_source is not None else 2) * 1024 * 1024
    if len(result.encode('utf-8')) > limit:
        raise ValueError('The rendered preview exceeds its size limit; preview a smaller document.')
    return result
