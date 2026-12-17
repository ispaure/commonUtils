# PySide backend

Qt application setup, windows, common widgets, messages and progress dialogs. This is the canonical PySide backend; import it directly as `commonUtils.ui.pyside`.

Create a `QApplication` before creating widgets. Requires PySide6. Import `from commonUtils.ui import pyside as qt`.

`initialize_q_app()` installs a value-wheel policy for the whole application.
Wheel gestures over spin boxes (integer, floating point, date and time), closed
dropdowns, sliders and dials scroll the containing scroll area without changing
values, including focused controls and embedded line edits. Typing, keyboard
arrows and clicks retain their normal behavior. Open dropdown lists and scrollbars
still scroll. The policy covers existing/future widgets and direct PySide6 imports.
Hosts creating their own QApplication can call
`commonUtils.ui.pyside.wheel_policy.install_value_wheel_policy(app)`;
installation is idempotent. Shared INI and layered settings editors also install
it when constructed. Without a containing scroll area, these value controls
ignore wheel gestures.

On Windows, `initialize_q_app()` also installs `WindowDpiScaleFixer` once for the
application. It observes native DPI and move/resize messages, saves the logical
client QSize before a monitor crossing, and restores either dimension if it
drifts after Qt processes the change. Qt retains control of display scaling,
position and frame margins. Native resize gestures cancel a pending repair;
maximized/minimized/fullscreen windows and popups retain native sizing. Queued
repairs are cancelled when a window is destroyed.

Hosts constructing their own QApplication may call
`qt.install_window_dpi_scale_fixer(app)`; it returns the existing helper on Windows
and `None` on other platforms. Call `helper.close()` to uninstall it. The policy
does not change point sizes or address default-font differences between platforms.
Tests exercise real widgets with synthetic native Windows message sequences;
physical mixed-DPI monitor transitions still require Windows hardware validation.

On Linux, `initialize_q_app()` and `QtTestCase` first call
`ensure_ffmpeg_libraries()` from `media_libraries.py`. PySide6's Linux wheels
link Qt's FFmpeg media backend against `libbz2.so.1.0`, a name Debian and Ubuntu
provide but Fedora-family systems do not (they ship `libbz2.so.1`). Without it
Qt falls back to GStreamer, which may lack codecs or decode video without
delivering audio. The helper adds a `libbz2.so.1.0` link to the system library
inside the wheel's `PySide6/Qt/lib` folder, which FFmpeg searches first. It
leaves the system untouched, does nothing when the name already resolves, and
recreates the link if a reinstall or bzip2 update removes it. A read-only
environment keeps Qt's own fallback. Hosts constructing their own QApplication
should call it before creating media objects.

## Scroll areas

Use `qt.resizable_scroll_area(parent=None)` for a scroll area managed by a Qt
layout. It returns a resizable `QScrollArea` with the native frame and both
scrollbars shown as needed. Pass `framed=False` for a frameless pane or set
`horizontal_policy` and `vertical_policy` independently using
`Qt.ScrollBarPolicy`. Set the content with `area.setWidget(content)` and add
the area to its layout.

For a long path in a narrow panel, use `qt.selectable_path(text, parent=None)`.
It returns a frameless, read-only `QLineEdit` that scrolls its text instead of
widening the panel. Its tooltip holds the full path, and copying gives the path unchanged.

`qt.create_scroll_area(target, rect, rect_content)` is the fixed-geometry
factory. It returns the inner content widget and applies the configured ROG Ally
scrollbar dimensions. `qt.create_scroll_area_grid` builds a grid in that
content widget.

## Password fields

Import `password_field` from `commonUtils.ui.pyside.passwords` and pass an existing
`QLineEdit`. The helper returns the same field, starts masked, and adds one trailing
eye action. Repeated installation is idempotent. `field.visibility_action` is the
checkable action; its text and tooltip switch between Show password and Hide
password. Toggling preserves the value and selection; clearing masks it again.
`LineEdit(..., pw_field=True)` also installs this helper. The host owns secret
storage, validation, submission and lifetime.

## Selection and details

Import `SelectionDetails` from `commonUtils.ui.pyside.selection_details` for
a group box with a list on the left and details on the right. Below
`SelectionDetails.STACK_BELOW` pixels (380) the list moves above the details and
shrinks to its rows, so the section never forces its container to scroll sideways. Supply
`show_details(entry)` to populate `details_layout` on the GUI thread.
`set_entries(entries, label=...)` selects the first entry or clears the pane
when the list is empty. The widget disposes of the previous pane's child widgets
on every selection change. Add plain widgets to the detail layout, or use
`add_detail_action(label, callback, enabled=..., tooltip=...)` for a button
with a no-argument handler. The consumer owns entry discovery, action labels
and the operations themselves.

## Side pane widths

Import `fit_splitter_side(splitter, index, natural, store=None, key=None)` or
`fit_dock_side(window, dock, opposite, natural, store=None, key=None)` from
`commonUtils.ui.pyside.side_pane` for a side column beside resizable content.
`natural` is a callable returning the logical pixel width the column's own
controls need, such as its tab row or filter field. While automatic, the column
follows it on show, resize, font, style and layout changes; the neighbour with
the most stretch (or `opposite`, the dock across the separator) takes the rest.
Dragging the divider pins the dragged logical pixels: they hold as the window
grows or shrinks, with Qt clamping temporarily to neighbours' minimums.
`fit_dock_side` switches both docks' layouts from Qt's `SetMinAndMaxSize` to the
default constraint. Otherwise a row that is briefly wide (controls swapping
visibility) becomes the dock's permanent minimum and the column cannot return to
its natural width.
Double-clicking the divider, or `reset()`, returns to automatic. With a `store`
and `key`, the pinned width is saved once a drag settles and restored by the
next instance. `PaneWidthStore(path)` keeps widths as a small JSON object and
ignores damaged entries; the host owns its location. The returned
`SidePaneWidth` exposes `user_width`, `set_user_width(width)` and `natural`.

## Files

| File | Responsibility / public entry points |
| --- | --- |
| [__init__.py](../../../../../ui/pyside/__init__.py) | Qt facade, organized into focused implementation modules. |
| [_imports.py](../../../../../ui/pyside/_imports.py) | Package exports and imports. |
| [application.py](../../../../../ui/pyside/application.py) | Application utilities; public API is commonUtils.ui.pyside. |
| [media_libraries.py](../../../../../ui/pyside/media_libraries.py) | Linux library names Qt's bundled FFmpeg media backend needs. |
| [wheel_policy.py](../../../../../ui/pyside/wheel_policy.py) | Application-wide wheel protection for value controls. |
| [window_dpi.py](../../../../../ui/pyside/window_dpi.py) | Windows-only preservation of logical window sizes across DPI changes. |
| [messages.py](../../../../../ui/pyside/messages.py) | Messages utilities; public API is commonUtils.ui.pyside. |
| [progress.py](../../../../../ui/pyside/progress.py) | Progress utilities; public API is commonUtils.ui.pyside. |
| [passwords.py](../../../../../ui/pyside/passwords.py) | Password masking and accessible reveal action. |
| [selection_details.py](../../../../../ui/pyside/selection_details.py) | List selection and detail actions. |
| [side_pane.py](../../../../../ui/pyside/side_pane.py) | Natural-width side columns that keep a dragged pixel width. |
| [widgets.py](../../../../../ui/pyside/widgets.py) | Widgets utilities; public API is commonUtils.ui.pyside. |
| [windows.py](../../../../../ui/pyside/windows.py) | Windows utilities; public API is commonUtils.ui.pyside. |

[Parent guide](../ui.md)

This is the desktop Qt facade, including its existing file-dialog exports.
Explicit import on iOS/Android raises `UnsupportedCapabilityError` before loading
Qt binaries. Portable document/file modules do not import this facade; a mobile
UI and document picker remain future host integrations.

### Search input delay

`connect_search(field, callback, pass_text=False)` connects a QLineEdit through
a parent-owned, single-shot 300 ms timer. The callback receives no arguments by
default; pass_text=True supplies the latest field text. Each edit restarts the
timer. Explicit Find/Next/Previous commands can still execute immediately.

## Still-image display

`ui.pyside.raster.raster_image(data)` decodes image bytes to a QImage. Hosts can call `install_raster_decoder` to supply their own codec selection. `ui.pyside.image_view.ImageView` displays a QPixmap with fit-to-window or fit-to-width sizing, smooth wheel zoom and direct trackpad pinch. Create the view on the Qt GUI thread and call `set_pixmap` to display the image.
