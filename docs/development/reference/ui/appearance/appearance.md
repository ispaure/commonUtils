# Shared UI appearance

Opt-in themes, live font styling and palette-aware painted icons.

A host can install `ThemeController.set_variant(callable)` after applying the
shared theme. The callable receives the configured colors and resolved system
dark flag and returns effective `ThemeColors` plus optional stylesheet rules
before the host's initial stylesheet. System appearance changes reapply the
variant. Pass `None` to restore the shared theme.

Import implementations from `commonUtils.ui.appearance.<module>`.
Import widgets and helpers directly from these modules. Package imports do not
eagerly load their widgets. Former flat `commonUtils.ui.<module>` forwarding
modules have been removed; update imports and mock patch targets to this package.

## Modules

- `theme`
- `styling`
- `icons`
- `formatting_glyphs`: shared vector geometry and inline SVG, without GUI imports
- `formatting_icons`: palette-aware Qt adapter for the same geometry
- `status_line`: compact, muted, UI-font footers and native status-bar styling
- `spacing`: named layout gaps and margins for desktop panels

`StatusLine(text='', parent=None)` matches File Browser's italic, muted footer.
It stays one line and elides visible text; `text()`, tooltip and accessible
description retain the complete message. `clear()` clears all three. Font changes
follow the shared UI role, not the content/reading/code font. Standalone labels
include 10-pixel horizontal and 6-pixel vertical padding; hosts with their own
footer row can override margins. Long messages cannot expand a workspace's height.
`style_status_bar(bar)` applies the same font/color to a QStatusBar without moving
its existing controls or changing timed-message behavior. Both require QApplication.
File Browser's `IndexStatusLabel` retains its public name as a specialized subclass
with outer padding supplied by its workspace row. `StatusBarRow` and
`install_status_row` give every window the same full-width status bar; see
[shared styling](../styling.md#window-status-bar).

The Slate theme separates regions with hairlines rather than frames. Docked-pane
separators keep a 5-pixel grab area and draw a centred 1-pixel line in the
`Mid` palette colour, without dotted grips.

The shared font controller guards each widget while applying a role and callback.
FontChange events raised by `setFont` or callback formatting cannot recursively
reapply the same widget's role. This preserves component treatments such as
italic footers with application-wide styling enabled.

[Styling contracts](../styling.md) and [UI setup](../ui.md).

Theme changes retain the existing Fusion engine and coalesce system notifications.
Resolved font roles are cached; repeated control polish does not rebind unchanged roles.

## Formatting icons

`formatting_glyphs.py` owns the 24-point vector paths shared by Qt Markdown
controls and native WebView editors. `formatting_svg()` emits inline vectors
using the control's current color; the containing button supplies its accessible
name and tooltip. `formatting_icons.FormattingIcon` paints those same paths
through the palette-aware `set_painted_icon()` adapter. Keep geometry in the
shared module so desktop and mobile cannot drift into different icon sets.

## Named spacing

`ui.appearance.spacing` names the desktop layout scale: `NONE` (0), `HAIRLINE`
(2), `TIGHT` (4), `NORMAL` (6), `RELAXED` (8), `GROUP` (12) and `SECTION` (16)
pixels. Use them in `setSpacing` and, through `margins(all)`,
`margins(horizontal, vertical)` or `margins(left, top, right, bottom)`, in
`setContentsMargins(*...)`; `NO_MARGINS` is `(0, 0, 0, 0)`. Values off the scale
stay literal until a design decision moves them onto it.

## Painted icons

`ui.appearance.icons.painted_icon(painter_type, key, *, sizes=ICON_SIZES)`
renders `painter_type(key).paint(...)` into a cached native `QIcon` at each
logical size in `sizes` (16, 24 and 32 by default) at 1x and 2x, in every icon
mode, for the current palette. `set_painted_icon(target, painter_type, key, *, sizes=...)`
sets that icon on a button or action and repaints it when the theme changes.
Painters usually subclass `ui.readers.reader_chrome.ReaderIcon`; the key must be
hashable, so options such as a badge count or a fixed colour go in a tuple key.
Pass `sizes` when a control shows the icon at another size (for example 20 or 28
pixels) so it is drawn natively rather than scaled.

## Portable color calculations

`ui.appearance.colors` provides `argb(hex_color)`, `contrast_ratio(first, second)`,
`readable_accent(accent, foreground, background)` and `black_or_white_text(rgb)`.
The text helper accepts three sRGB channels in the range 0 to 1. Qt callers can
pass the RGB channels from `QColor.getRgbF()` directly. The integer helpers accept
signed Android ARGB values. Accent blending moves toward the supplied foreground
until reaching 4.5:1 contrast or falling back to that foreground. These calculations
do not import Qt or Toga. Native painting and role providers are documented in the
[native surface guide](../native/native.md#surface-appearance-primitives).
