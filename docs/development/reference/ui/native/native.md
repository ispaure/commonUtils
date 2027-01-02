# Native Toga components

Use `ui.native.presentation.TOUCH_TARGET` for the standard 48-point or 48-dp
control size. Rows that need more space can set a larger minimum.

For independently compiled Swift extension components, see
[native iOS widget values](widget-values.md). For host and join screens, see
[native room screens](rooms/rooms.md). For touch feedback and hardware-keyboard
shortcuts, see [native haptics and key commands](input.md).

This optional package supplies Toga navigation and native image gestures.
Importing `commonUtils.ui.native` or `navigation_state` loads no toolkit.
Import `navigation`, `routes` or `image_canvas` explicitly in a Toga host.
The consumer selects and installs its Toga backend and owns application workflows.

The namespace also preserves the existing desktop `display_msg_box_ok` and
`display_msg_box_ok_cancel` APIs. They load the desktop dialog backend only when
called; importing the native navigation package does not load a UI toolkit.

## Panning titles

Use `commonUtils.ui.native.panning_title.PanningTitleLabel` for an opt-in,
single-line Toga heading. Short text stays still. A clipped mobile title pans
once and keeps its touch target fixed. The host owns taps, long presses and
what appears in a location dialog. If navigation reuses a label for a different
item with the same name, call its `restart_pan()` method to replay the title.

```python
from commonUtils.ui.native.panning_title import PanningTitleLabel

folder_title = PanningTitleLabel("Project notes")
folder_title.text = current_folder_name
```

For UIKit controls, compile `ui/native/ios/ScrollingTitle.m` into the app and
use `apple_title_class()` from Python or `CommonUtilsPanningTitle` from
Objective-C. The label follows the filename's reading direction and respects
Reduce Motion and Increase Contrast. For an existing Android single-line
`TextView`, compile `ui/native/android` and call `configure_android_title(view)`.
Call `set_android_title_motion_suppressed(True)` for an application-wide mode
such as E Ink. Passing `False` restores the system motion and contrast policy.

## Recycled lists

`ListAppearance.contrast_selection` optionally supplies a pair of palette role
names for the selected background and selected text. Both native list backends
use those roles while high contrast is active. The default selection behavior
continues to apply when no roles are supplied.


`ui.native.recycled_list.RecycledList` extends Toga DetailedList with recycled
UITableView cells on iOS and a Java ListView adapter on Android. Import it
explicitly; Toga remains optional for non-native consumers. The Android host must
compile `ui/native/android` as a Java source root, including
`io.github.ispaure.commonutils.FileListView`.

Rows supply `title`, `subtitle`, `folder` and `icon` (a Toga image or `None`).
For incremental thumbnails, also supply `index` and `thumbnail`; mutate the
current source row to update its visible image without rebuilding the table.
`on_visible(row)` reports rows needing images, `on_select` activates a row, and
`on_primary_action(row=...)` handles contextual actions. `select_index(index)`
changes selection without activation. `clear()` scrubs rows and selection.
Use `primary_action=None` when contextual actions are unavailable.
On Android, long-press and the row's contextual button both dispatch
`on_primary_action`. On iOS, rows without a `menu_provider` use the same handler
for the contextual button and a long-press when it begins. The hold resolves the
current cell and reuses the button's source-identity and enabled checks, without
activating the row. Hosts supplying a deferred `menu_provider` retain UIKit's
button menu presentation.

`ListAppearance` injects `palette(dark)`, `apple_color(role)`, `high_contrast()`
and `icon(folder)` callbacks, plus positive integer native dimensions:
`row_height=48`, `body_text=17`, `caption_text=13`, `icon_size=28`. Text dimensions
configure Android's sp fonts; UIKit retains native text fonts. Palette roles are
`text`, `muted`, `surface`, `hover`, `accent` and `border`; Apple also accepts
`transparent`. Defaults use neutral Android colors and semantic UIKit colors.
Hosts call `refresh_palette()` for Android theme/high-contrast changes; Apple
color callbacks should return dynamic colors. No app-wide theme registry is
installed by the shared component.
UIKit cells use a 12-point leading gutter; the image
point size reserves the icon slot without adding it again to the separator inset.
Android retains the injected icon size and uses 6 dp between icon and text,
with 4 dp between text and the contextual action target.
Both platforms reserve a square contextual button as wide as the row height
(48 points/dp by default), with a 4-unit gap from the filename label. The glyph
keeps its existing size. UIKit cells reclaim the default accessory gutter after
native layout. Hit testing stays within the reserved slot, keeping filename
and neighboring-row actions separate.
iOS places the button 4 points from the trailing safe edge, increasing that to
8 points for a scrollable list with a vertical scrollbar. Android uses a 4 dp
row gutter plus a 2 dp gap outside the rows before its separately reserved scrollbar.

`thumbnail_image(image, size=28)` fits a row image while preserving the UIKit
renderer scale on Retina devices. Generic browsing composition and its lifecycle
are described in the [native browser guide](../native_browser/native_browser.md).

### Mobile tree rows

Android and UIKit recycling can present an indented tree without constructing Toga
controls per item. Set `tree_actions` on the `RecycledList` to a controller with
`toggle(row)`, `start_drag(row)`, `can_drop(row)`, `drop(row)`, `end_drag()` and an
opaque `drag_token`. UIKit also calls `current(row)` to verify the consumer's
active scope before native disclosure or drag/drop callbacks. Boolean drag callbacks run synchronously; `toggle` owns any
async scheduling. Rows add `tree_depth`, `tree_expanded` (`None` hides disclosure,
otherwise a boolean), and `tree_landing`. An optional `tree_landing_icon` supplies
the folder-page glyph. Landing titles are underlined. Native cells own disclosure,
actions, indentation and local icon drags; only visible cells are created.

Callbacks reject replaced generations/row identities, disabled lists and source publication.
Replacing/clearing a source ends its drag and scrubs attached/recycled private
labels, images and callbacks. UIKit tracks bound cells so source retirement also
scrubs cells retained by a hidden/detached table. Clip data contains only the host's opaque token;
the controller owns authorization and the actual mutation. Ordinary lists retain
their existing row layout. UIKit uses reusable native disclosure buttons, label
indentation/attributed landing titles, and application-local drag/drop delegates.
The native adapter owns cell reuse; the controller owns file identity and policy.
Python-backed Objective-C cell fields are assigned Python `None` before native
initialization, and drag/drop delegates receive their identity before attachment.
Zeroed UIKit ivars are NULL pointers, which Rubicon cannot unbox as Python objects.


## Configurable navigation

`NativeNavigationHost(items, state=None, on_select=None, prefer_sidebar=True)`
accepts one to seven `(identity, label, Apple symbol, Android drawable name)` tuples.
Identities must be unique. Android's `home` icon name selects the vector house;
other names resolve through `android.R.drawable`. The optional state must have
the same destinations in the same order. Labels and destinations are caller data.

For six or seven destinations Android uses the bundled
`ExpandedBottomNavigationView`, with evenly measured compact icon cells; include
`ui/native/android` in the application Java sources. The shared host installs it
before creating backend option references and retains it when replacing chrome.
The rail still uses Material navigation. UIKit retains its native overflow
presentation on compact devices; applications must use destination identities
instead of fixed numeric tab positions. `navigation_for(identity)` resolves the
actual navigation stack when UIKit More reparents a tab root;
`content_controller(identity)` resolves its visible controller. Route delegates
forward More selection callbacks and exclude its list from document route depth.

`install(window)` establishes native containment and layout/keyboard listeners;
`uninstall()` restores them, and `dispose()` retires the host's widgets and
callbacks. `activate(identity)` selects a destination without rebuilding views.
`Routes(host, guard, changed, intent=None)` retains a separate stack per destination.
The guard controls navigation, and the consumer decides document-close behavior.
Install/uninstall routes with their host to register/remove native Back delegates.

### Lifetime ownership before backend changes

| Owner | Installation and retention | Retirement |
| --- | --- | --- |
| `NativeNavigationHost` | One installed window and adapter, or an inactive Apple draft awaiting cleanup; adapter retains original containment/layout/listener bindings | `uninstall` restores chrome before disposing the adapter, then clears adapter/window. The host permits reinstall while retaining selected destination; a second simultaneous install is refused. Retired layout/selection callbacks do nothing. Android forwards the already-bound Toga resize handler without adding a window argument and restores that exact wrapper. `dispose` also clears the host selection callback. |
| `ImageCanvas` | Backend retains gestures/listeners; Apple native delegate ownership is weak | `dispose` clears pixels and page/toggle/magnifier callbacks, disables magnification, then detaches the native delegate/listener. Retire permanently before releasing a page. |
| `NativeSpeech` | Backend owns engine/delegate or Java progress listener; notifications marshal onto the supplied loop | `close` marks the engine closed/not ready and clears voices and presentation callbacks before stopping it, then detaches native callbacks. Deliveries check closed state both before scheduling and when the loop executes them. `stop` alone permits reuse; `close` does not. |

The host pairs adapter installation with uninstallation; direct backend `dispose`
methods are not an independent public idempotence contract. A draft owner that
allocates controls before admission must retire rejected controls itself.
Android checks the supplied window's resize interface before replacing controls;
failed admission clears the host's window so it can retry. This is not a general
rollback guarantee for failures partway through native construction.

Apple construction records each returned notification token immediately. Its
native window and leaf layout dispatchers stay inactive during assembly and become
inactive before rollback or disposal. The static `layout_content(container)` hook
remains available to consumer extensions; installed dispatchers check the owner's
liveness before invoking those extensions. Direct calls to that hook remain the
caller's responsibility.

If Apple base construction raises, staged cleanup attempts to restore the saved
controller/container bindings, titles/images, tab and More stack/selection,
sidebar mode, containment, geometry, window callbacks and size getter. It does not
call full `dispose` on an incomplete adapter. A controller already owned by a
foreign parent is rejected before changing its containment. Replacement of the
saved native More owner is reported as incomplete cleanup rather than adopting its
old private list into an unknown tree.
Normal disposal also preserves an admitted, already attached expected parent;
it detaches only containment acquired by this adapter. This remains true when a
consumer constructor extension fails and its completed base is disposed.

The original construction exception is re-raised. If cleanup also fails, the host
retains the inactive draft and its window, leaves the installed `adapter` slot
empty, and refuses another `install`. Call `uninstall()` to retry cleanup; it
raises grouped cleanup errors while any operation remains unsuccessful and clears
the draft/window only on success. A failed observer removal retains its token;
independent removals are still attempted, and subsequent attempts target only
failed tokens. This also applies when observer removal interrupts normal
uninstallation: the host retains the installed adapter until disposal succeeds.
Original layout callbacks are restored only after their native state is restored.
Nested installation is refused while an Apple constructor is running; if initial
layout retires its draft, base construction raises before returning to a consumer
constructor extension. The retired draft is not published as the installed adapter;
an exception raised by the layout callback itself remains the original exception.

Consumer constructor extensions that fail after base construction have their
normal disposer invoked before the saved base state is restored. Extensions must
retain and retire their own resources, including partial acquisitions. Neither
this boundary nor the shared rollback reverses arbitrary application work invoked
by initial resize, unreturned native acquisitions, or unknown UIKit mutations.
Native operations may continue failing; retaining an inactive owner is not proof
that its native resources have been released.

`test_native_apple_navigation_construction` injects registration and construction failures,
tracks active registrations separately from removal attempts, tests cleanup retry
and primary-exception identity, and exercises retained layout/notification
callbacks, synchronous leaf layout, saved More state and consumer hook signatures.
Its bridge models explicit mutations; it does not certify UIKit's implicit
containment, autorelease or More-controller behavior. Native acceptance still
requires iPhone/iPad overflow/sidebar selection, independent scenes, keyboard and
rotation behavior, extension cleanup, and repeated failure/retry/uninstall on the
supported backend. Keep the `test_native_` filename prefix: Logistics selects it
for the Toga-required shared-test leg. From the Logistics checkout root, run:

```sh
python3 dev.py test shared test_native_apple_navigation_construction.py
```

`test_native_owner_lifetimes` covers host reinstall/restoration, fake native canvas
detachment, retired layout dispatch, bound resize forwarding and queued speech
suppression/presentation-owner release. Keyboard/gesture fixtures cover existing
chrome restoration separately. These are dummy/fake contracts, not native proof.

Logistics owns an isolated `native_lifecycle_probe` and external driver. Native
simulator/emulator runs exercise repeated navigation install/uninstall, chrome
restoration, canvas zoom and gesture retirement, speech stop/restart and close,
plus background/resume with each owner live. They record loaded source or packaged
bytecode fingerprints. Keep the consumer's exact target/build scope with its
evidence; these runs do not replace the broader acceptance matrix below.

Before moving embedded Apple/Android factories or upgrading their backend
assumptions, validate rotation and independent windows, IME/chrome restoration,
pinch/pan/edge paging and magnifier gestures, voice interruption and repeated
install/dispose with late notifications on supported native hosts. Preserve paired
allocation/restoration and callback ownership throughout such a change.

### Factory construction

Navigation constructors keep admission, saved bindings and final publication in
one owner. Apple observer registration and child-controller assembly have named
private stages; Android bottom-bar replacement, weak selection-listener binding
and menu population do too. Apple keeps a draft outside the installed adapter slot
until its constructor and consumer extensions return. Its cleanup flags identify
which native restoration stages remain pending; full disposal is used only after
base construction completed. Callbacks and `dispose` remain on the existing
adapters. Platform imports stay lazy inside the native construction path.

Canvas construction separates Apple gesture wiring and magnifier/lens-control
allocation from layout and gesture delivery, and Android page-listener binding
from view setup. The backend classes remain in their lazy factories; cached
Objective-C classes, native selectors and ownership links are unchanged.

Speech uses private lazy factories for Android weak listener proxies and the
cached Apple delegate class. `NativeSpeech.android`/`apple` still own engine
allocation, listener/delegate retention and voice setup; runtime delivery and
shutdown remain on `NativeSpeech`. AVFoundation loads before protocol lookup,
and the module's existing delegate cache still prevents duplicate class registration.

On iOS, a software keyboard in an active scene's owning key window temporarily
hides destination tabs and restores their previous visibility on dismissal or
host uninstallation.
Each scene can retain its own key window while inactive. The adapter therefore
reconciles scene activation and window key changes as well as keyboard-frame
notifications. It retains the last raw screen-coordinate frame, converts it again
for the owning window, and releases added insets/tabs while that scene is inactive
or unbound. Scene notifications are filtered against the window's current scene,
including child windows bound after adapter construction. Disposal unregisters
every observer; queued focus reconciliation checks the retired-owner flag.
UIKit's tab-bar visibility API releases the tab bar's safe-area reservation on
iOS 18 and later; older systems use native view visibility. Floating keyboards
hide the tabs without claiming a full-width keyboard inset. Immersive reader
chrome keeps independent restoration ownership; leaving a reader while typing
reapplies temporary keyboard suppression.
On Android, `update_keyboard_inset()` pads the navigation root by the software
keyboard's overlap only. The window's visible frame also excludes the system
navigation bar. A host that draws a document beneath that bar keeps the space
while no keyboard is shown.
`set_keyboard_tabs_hidden(modern, hidden)` owns both Apple destination surfaces.
When the adapter uses the iPad sidebar, hiding snapshots its mode and visibility,
collapses the sidebar and uses tab-only mode to remove the sidebar toggle before
hiding the bar. Repeated hiding preserves that snapshot; showing restores it.
Immersive chrome uses this same path so keyboard/document transitions share
restoration without losing the original sidebar presentation.

`tabs_hidden()` reports the active UIKit tab-container visibility, which can differ
from `tabBar.isHidden`. Keyboard geometry changes coalesce a consumer resize
callback even when the window dimensions stay constant, so callers can release
floating-bar clearance and reflow their content.
Android bottom-bar/rail transitions suppress Toga's programmatic selection event;
rotation changes presentation without invoking host navigation or retiring routes.

`host.chrome.set_hidden(hidden, navigation=None)` hides native bars and restores
their previous visibility. A consumer with a custom split/detail controller can
supply that navigation controller explicitly. Screen changes must reconcile
visibility. On Android, hidden mode also hides system status/navigation bars with
`WindowInsetsControllerCompat` and allows temporary edge-swipe revelation. It
snapshots each bar's original visibility and system-bar behavior once per hidden
context and restores them on exit. Insets are reapplied so host content can use
the newly available viewport. `chrome.restore()` runs during host uninstallation.
The Android adapter retains LinearLayout's weighted/MATCH_PARENT content sizing
after each Toga refresh; measured child sizes must not freeze the viewport during
rail, system-bar or window-size transitions.
The Android adapter disables Material 1.12's automatic bottom-navigation inset
listener: the window/host already reserves system and keyboard space. Otherwise
Material adds the IME height as bar padding during `adjustResize`, expanding the
bar until the weighted content has no height. Destination buttons retain their
normal height above the keyboard. When the IME leaves less than 400 logical units
of visible window height, the adapter temporarily hides application navigation
and the title bar until dismissal. It latches this state through layout changes
and rail transitions, restores original visibility, and yields to immersive
reader chrome ownership. System bars remain under their existing owner.
The adapter also removes Toga's 100-unit root height floor while installed, so
very short IME viewports use the actual window allocation instead of overflowing.

`host.chrome.set_page_swipes(active, navigation=None)` reserves horizontal reader
gestures by disabling the Apple navigation controller's edge and, when available,
content-pop recognizers. Hosts reconcile it on screen changes independently of
bar visibility. Leaving the reader, changing controllers or uninstalling restores
the recognizers' original enabled states; explicit Back buttons remain available.

## Reader bar visibility

Apple navigation bar suppression is idempotent: reasserting the same tab/sidebar
visibility must not enqueue another keyboard-layout resize. Fullscreen readers
reapply their bar policy during host resize; unconditional resize scheduling
would create a self-sustaining layout loop. Real tab visibility, sidebar mode or
sidebar visibility changes still request layout, and restoration retains the
original presentation. `test_native_keyboard_layout.py` covers repeated hides,
repeated restores and sidebar restoration alongside keyboard/reader ownership.

## Native image canvas

`ImageCanvas(image=None, on_page=None, on_toggle=None, on_tap=None, page_swipes_at_edges=False, magnifier_enabled=False, magnifier_zoom=190, on_magnifier_zoom=None, page_axis='horizontal', description=..., **kwargs)`
extends Toga ImageView. It fits and centers an image, bounds zoom to 1–6, allows
pan while zoomed, and emits left/right paging callbacks at fit scale. It does not
load files, determine page order, decrypt content or save positions. Supply a
description appropriate to the consumer's content. Set `page_axis='vertical'`
at construction for up/down paging (up emits +1, down emits -1); the default
horizontal axis retains left/right paging. Both axes retain tap, pinch/pan and
hold-lens arbitration, and page swipes require fit scale.
`on_tap(x, y)` optionally receives a recognized direct-finger tap as normalized
image coordinates (top-left origin), including native zoom, pan and centering.
Return True to consume the tap; otherwise the existing on_toggle callback runs.
Letterbox taps retain that fallback. Movement, multitouch and hold recognition
remain owned by native gesture arbitration; Pencil/stylus input never calls
on_tap. Android hosts must compile the updated ImageCanvasView callback bridge.
Disposal clears on_tap with the other callbacks.
Set `page_swipes_at_edges=True` to accept Apple paging swipes within the outer
24 points too. The host must also reserve paging through `chrome.set_page_swipes`
to prevent navigation pop gestures from competing; tap edge filtering is retained.

A host can set `ImageCanvas.apple_picture_factory` before constructing Apple canvases. The factory returns a `UIView` with a readable and writable `image` property and a `contentMode` setter. Both the page and magnifier use it.

`ui.native.apple_raster.install_apple_views()` uses the layer-backed still-image view for Toga and ImageCanvas. Apple hosts compile `ui/native/ios/RasterView.m` into their app. Pass `use_uikit_view=True` for the UIKit image view. Decoding and deciding when to use that compatibility path belong to the host.

Set `magnifier_enabled=True` to opt into the iOS/Android hold lens (off by
default). Hold 400 ms, drag to move the lens, release to dismiss. The lens
magnifies the image beneath its own center, using decoded pixels in memory,
and suppresses tap/paging while active. Its 180×140 logical-unit size scales
with the viewport’s shorter side, up to 360×280 on tablets. The lens stays
inside the viewport; continued dragging toward an edge moves the sample toward
the viewport border independently of the lens frame, including the bottom edge.
Its frame is lowered by 4.5% of the viewport height from the original
36-unit above-finger gap, allowing overlap with the finger. It clamps at the edges. Image margins remain blank rather than snapping to the image edge.
Keep the original finger holding the image and tap the 33-unit −/+ buttons
with another finger to change `magnifier_zoom` through 150, 170, 190, 210, 230 and
250 percent (default 190). The + control sits at the upper-left corner and − at the bottom-left corner,
6 units outward and extending 9 units beyond the lens, clamped to the viewport. No percentage
label overlays the image.
UIKit adds the buttons as siblings of the clipped lens; Android uses a split-touch
popup along the lens's left edge. The original hold stays on the image; button taps do not
page or toggle controls. UIKit drag updates translate existing image/button centers;
sizes and enabled states update when the lens layout or zoom changes. Android
coalesces popup movement to display frames and updates enabled/alpha states only
when zoom changes. Releasing the original hold dismisses the lens and buttons,
including pending Android movement callbacks.
`on_magnifier_zoom(canvas, percent)` receives a requested change before applying it;
return `False` to reject a failed host save. Assigning `magnifier_zoom` updates a
visible lens without firing the callback. `change_magnifier_zoom(direction)` steps
once and `request_magnifier_zoom(percent)` requests an explicit supported level.
A host can call `configure_magnifier(minimum, maximum, step)` to set an inclusive
range. Both endpoints must be positive and align to the step, and the current
zoom must remain valid. The same levels drive assignment and both native buttons.
Android hosts using custom levels must compile the matching Java bridge.
The host owns persistence and synchronization across canvases. A second finger
away from the buttons still cancels the lens for ordinary image pinch zoom. Disabling the property, replacing the image, resizing,
detaching or disposing clears the overlay and pending hold. Hosts own eligibility
such as fullscreen-only use; the canvas has no comic or fullscreen policy.

Use `set_zoom(value)` and `fit_page()` for commands. `dispose()` clears image,
callbacks and native gesture ownership before a page is permanently retired.
Setting `image=None` alone supports temporary suspension and later reuse.

## Consumer packaging

The Android host must compile the Java sources under this package's `android/`
directory, including `ImageCanvasView` and `NavigationBack` in
`io.github.ispaure.commonutils`. These require the AndroidX/Material dependencies
provided by the validated Toga Android host. Include that directory in the
generated Gradle Java source set; copying Python alone is insufficient.

`tools.mobile_ci.stage` includes native Python/Java sources. Local untracked native
sources require `allow_dirty=True` and mark the manifest dirty. Release staging
requires committed sources. Consumers must include Java bytes in their source
fingerprint and propagate the dirty flag into release validation.

Current adapters were developed against Toga 0.5.7. Backend internals and native
lifecycles require validation when upgrading; this is not a promise of compatibility
with every Toga version. Host tests cover consumer independence and portable
imports; real iOS/Android checks cover containment, gestures, Back and layout.

[Shared UI guide](../ui.md)

## Cooperative event loops

`event_loop.bind_cooperative_loop(loop)` restores the owned running-loop context
around Toga 0.5.7 Android cooperative dispatch, then restores the native caller's
context. Repeated binding is idempotent; loops without `run_delayed_tasks` are
unchanged. This imports asyncio only, without selecting a UI backend.

## Memory and configuration notifications

`memory.MemoryPressure(app, on_pressure=..., on_configuration=None)` subscribes
to iOS memory warnings and Android component callbacks. Delivery uses the app's
asyncio loop; bound callbacks are weakly held. `dispose()` unregisters listeners
and suppresses already queued notifications. The host owns active-window guards,
resource release and theme updates. Unsupported backends install no native hooks.

## System documents

`documents.pick_document(app, title=...)` returns `(access, reference)` or None
on cancellation. `runtime.resources.documents` supplies scoped iOS NSURL, Android
ContentResolver and local-path stream adapters. Access closes with the context;
no persistent grants or bookmarks are retained. Import into host-owned storage
while that context is open.

`documents.pick_ios(app, folders_only=True)` uses the Files directory picker on
iOS 13 and later. It returns the access adapter and selected directory URL or
`None` on cancellation. The host must start security-scoped access before
using the directory and stop it once for each successful start. The picker
does not retain a bookmark. Image selection and export are separate modes.

`documents.export_stream(app, name, open_source, mime_type=...)` selects a system
destination and streams from a context-manager factory. Names must be single file
names. The host supplies MIME type, limits and content policy. Android output
closes on failure; iOS stages in app data and removes staging after picker completion
or cancellation. Local exports stage before replacement and retain the old file on
copy failure. Local destinations respect the host's registered provider boundaries
before source access and again before publication; denied exports remove their
own staging file. Native providers determine their own publication guarantees.

## Menus and presentation

`menus.NativeMenu(button, actions, invoke=..., context=..., fallback=...)` builds
Apple primary-action menus or Android anchored popups. Actions are `(title, callback)`
pairs; `invoke(callback)` performs host guards/scheduling. `context()` supplies the
Android activity and `fallback()` supplies other-backend UI. `dispose()` detaches
native callbacks and rejects stale actions. Hosts retain the menu with its view.
Deferred recycled-row menus retain the copied Objective-C completion owner across
asynchronous command loading; a Rubicon `ObjCBlock` alone retains only its pointer.
Recycled rows may carry `hidden=True` to mute their title on iOS and Android.
Every cell bind restores the current row's colour, including after recycling;
Android selected rows retain the palette's selection foreground for contrast.

`presentation` supplies `surface`, `list_button`, `template_icon` and
`scroll_content`: optional native colour/tint/row behavior and fresh scroll parenting
for the pinned Toga layout engine. They do not choose destinations or document policy.

`hierarchy_row(label, depth=0, expanded=None, on_toggle=None, on_activate=None,
selected=False)` provides distinct 48-unit disclosure/title targets, reserving
matching columns for leaves. `HierarchyList(entries, choose, row_style=None,
selected=None)` consumes preorder entries with `label` and `depth`, owns collapsed
rows, and passes the original entry to `choose`. `selected(entry)` identifies the
current destination; `row_style(row, selected)` lets hosts apply their palette.
Rows expose `disclosure` and `title_button`; no filesystem or navigation policy
is embedded. The Markdown wiki uses the same row builder for folder/page actions.

## Native text search

`editor_search.EditorSearch(editor, container, insertion_index=1)` supplies literal
Find/Replace, case matching, wrapping and native UTF-16 selection for a Toga text
input. `toggle()` inserts/removes its panel. Call `changed()` when editor text
changes to invalidate the retained match. The host owns drafts, session guards,
read-only policy and saving. No Qt search widget is imported.

## Markdown documentation wiki

Explicitly import `ui.native.markdown.MarkdownWikiView` in a Toga host. It takes
`directory` (Directory or path), optional initial `path`, `width=390`,
`font_size=16` and optional `render(text, font_size, local_links=True) -> HTML`.
Place its `view` widget in your host and call `reflow(width)` on resize.
The default inert renderer, `ui.native.markdown_preview`, requires the pure-Python
`markdown-it-py` package (Logistics pins 4.2.0 in its mobile manifest). It renders
CommonMark plus tables and strikethrough, including nested lists, quotes, emphasis,
reference links and heading IDs. With `local_links=True`, bare `[[Page]]` and
aliased wiki links render as local anchors; the host owns destination lookup.
Code spans and image embeds are not treated as wiki links.
HTML is escaped, image alt text is displayed,
and external links remain inert. Tables/code scroll horizontally without widening
the page. Input/output limits remain 1/2 MiB, without scripts or remote resources. A host renderer may inject its
own CSS palette. Neither module imports Qt or a consumer application.

The read-only view owns its nested folder controls, inline file/title or source
text search, page selection and relative Markdown links. A hamburger toggles the tree in narrow allocations; when the tree and article
fit together it pins the tree beside the article. Browse state
survives page changes and resizing. Links open only cataloged local pages. Hosts own routing,
close behavior and document editing. Directory/title/search rules come from
`formats.markdown.wiki.MarkdownWiki`, shared with the Qt Markdown viewer. Import
the Qt or native entry point explicitly for the host toolkit; importing one does
not require installing the other toolkit.

The wiki top bar exposes Back/Forward history and Up via `back()`, `forward()` and
`up()` (success booleans). Only successful page opens enter history; opening a new
page after Back drops forward history. Failed history loads retain the current
position. `MarkdownWiki.parent_page(path)` supplies shared Up semantics: an article
opens its containing folder's landing page, a landing page opens its parent's,
and the root accepts README/index fallbacks. Missing parents disable Up.

## Adaptive sidebar and detail

`ui.native.adaptive.AdaptiveSidebar(sidebar, detail, width=..., policy=...)` mounts
retained widgets in its `view`. Put its accessible `menu_button` in a toolbar;
`toggle()`, `show_sidebar()` and `show_detail()` switch compact views. Hosts call
`reflow(usable_width)` after native layout/resize. `expanded` reports whether both
panes fit. Widgets, queries and application state are never recreated by reflow.

`SidebarPolicy` uses a sidebar width, minimum detail width and gap (260 + 448 + 12
by default). These are logical units: iOS points or Android dp, after safe areas,
rails and app-specific margins. `allocated_width(widget, fallback)` measures the
parent's native allocation, converts Android pixels by display density, and caps
it at the host's current window/pane width. Use this instead of physical screen
resolution, device names or a tablet flag. `SidebarPolicy` and measurement can be
imported without Toga or Qt; constructing a pair explicitly loads Toga.

The Markdown wiki subtracts its own 24-point horizontal margins and hides the
hamburger while its tree is pinned. Its host supplies the current destination's
content allocation, so split-screen, resizable iPad windows and foldables follow
the same fit rule. No iPhone Duo, iPad or Android model exception is needed.

`presentation.navigation_button(direction, label, on_press=..., enabled=...)`
supplies shared Back/Forward/Up controls with UIKit symbols, Android vectors,
accessible action labels and 48-point/dp touch targets. The wiki uses these arrows
alongside the hamburger; disabled history and parent actions remain disabled.

Relative page links resolve from the current source file, including `../`.
An extensionless destination tries `.md` and `.markdown`; a directory tries its
same-named page, README, then index. Linked Markdown may be outside the tree and
still participates in page history. Explicit local text/code links open the host
text editor separately and never enter wiki history; missing and binary files
report an inline error. Files are never executed.

Native hosts provide `MarkdownWikiView(..., open_file=callback)` for non-Markdown
text links. The callback receives the resolved Path and owns editor/session
presentation. Rendered hrefs encode the source-relative destination under the
current render URL so WebView URL normalization cannot discard parent segments.
Stale render URLs remain ignored. The view does not open arbitrary URL schemes.

Both `[test.md|Test]` (alias form) and `[Test](../../../../../ui/native/test.md)` (standard Markdown) show
Test and open test.md. The double-bracket `[[test.md|Test]]` form also works.
Alias-like text inside inline code or fenced code stays literal.

Tree rows reserve a 48-unit disclosure column for both pages and folders and
indent every child level by 20 logical units. Heading links scroll through a
host-evaluated, data-serialized DOM lookup, including fragments on linked pages;
this avoids Android WebView ignoring the HTML base URL. Document scripts remain
blocked by the content policy. `open_page(..., fragment="heading-id")` requests a
scroll after the page loads.

## Rendered Markdown search

`markdown_search.MarkdownPageSearch(web, container, insertion_index=0, valid=...)`
owns a transient two-row page search panel. `show()`/`hide()` insert/remove it;
`set_library_query(text)` supplies independent library marks. Call `loading()`
before replacing HTML and `loaded(reveal=True)` from the WebView load callback.
For explicit heading navigation use `reveal=False`, then scroll to the heading.
Preserve other load callbacks, including host font bindings. The validity callback
gates asynchronous evaluation/results; call `dispose()` before retiring private
content or an owner to clear queries, pending debounce and visible controls.

Search runs only through host-evaluated, JSON-serialized JavaScript. Authored
scripts remain blocked. Text ranges cover literal, case-insensitive matches across
inline elements, with block boundaries kept separate. Each scope retains at most
5,000 ranges. Modern WebViews use CSS highlight ranges; older engines paint empty,
pointer-transparent overlays that follow scroll/resize without splitting text
nodes. Both paths retain source DOM, links, user selection and speech marks.
Library queries can match raw Markdown/filenames that have no visible-page match.

`MarkdownWikiView.page_search` exposes this controller. Its navigation button
opens the article before showing search on a phone; hosts using a native toolbar
can expose `show_page_search` in their reader action menu instead.

## Wiki scopes and landing pages

A conventional wiki has a `docs/docs.md` scope landing, audience subfolders and
same-named nested pages such as `banana/banana.md`. Start pages with an H1 after
optional YAML properties; the heading supplies the visible title. Parent pages
should link to their children so the hierarchy also works outside the viewer.

Explicit Markdown links into another wiki replace the sidebar catalog with that
wiki's scope. Back and Forward restore the destination's scope as well. Search
clears when changing scopes so a previous query cannot hide the new guide.
`formats.markdown.wiki.documentation_root(path, fallback)` resolves conventional
scopes without application-specific ownership rules. Custom directories retain
the supplied root while browsing contained pages. This is navigation scoping,
not an access boundary; normal local-file access checks still apply.

## Native source editor

`code_input.CodeInput(loop=..., filename='', on_change=..., highlighting=True, **kwargs)`
extends Toga's MultilineTextInput. It retains the native keyboard, IME, undo and
selection. iOS draws a gutter over UITextView's text canvas; Android attaches
`CodeEditorSupport` to the existing EditText. Logical line numbers follow native
wrapped-line geometry and scrolling rather than estimating character widths.
On Android the input can shrink to 48 logical units instead of Toga's 100-unit
minimum, keeping a writing line and native padding inside short panes. Android disables fullscreen
IME extraction; Source mode keeps the application's toolbar and native editor.
Call `set_filename` on rename, `set_language(alias)` for an override (None restores
detection), and `dispose()` when retiring a view. Existing `.value`, `.readonly`
and EditorSearch contracts remain available; `backend_name` identifies the host
backend for native UTF-16 selection adapters. `language_selection` exposes the
shared `formats.code_language.LanguageSelection` used internally; `language` is
the effective ID and `language_override` exposes its selected ID. Filename and
text changes refresh detection while retaining manual overrides. Hosts may bind
their chooser to this same model; use `set_language` to apply a selection and
schedule native highlighting without emitting a text-change callback.

Hosts supply Pygments (Logistics pins 2.19.2). Language choices, filename detection
and the Blade grammar are shared with desktop under `formats.code_syntax` and
`formats.code_blade`. `formats.code_spans` produces colour spans and logical-line
starts in UTF-16 coordinates without importing Qt. Colouring runs after a typing
pause on a worker; changed text, language, filename or closed controls reject stale
results. Active IME composition defers recolouring. Native attributes/spans are
changed in place without replacing source text or its selection. Highlighting
falls back to plain text above 128 Ki characters or 20,000 coloured spans; line
numbers and editing remain available. The consumer owns save, private-memory,
restoration and Markdown preview policy. Compile CodeEditorSupport.java with the
other native bridge files on Android.

The Markdown tree scroll content uses the allocated sidebar width (260 logical
units when pinned, the available browse width on phones). This prevents iOS from
retaining the hidden tree's minimum intrinsic width when switching from article
to browse mode. Native documentation probes check the actual title-button frame.

Opening a page expands its ancestor folders, including after scope changes and
history navigation, so the current article is visible in the tree.

## Password entry

Import `PasswordInput` explicitly from `commonUtils.ui.native.password_input` in
an iOS or Android Toga host. Construct it with `placeholder`, `on_confirm` and
optional `style`. It supplies a native password field plus a 48-point eye button,
with accessible Show password / Hide password names and system-colour icons.
The row is at least 48 points tall. `value`, `enabled`, `focus()` and assignable
`on_confirm` delegate to the input; disabling also disables the eye button.
`field` exposes the underlying Toga input and `eye` exposes the reveal button.

`revealed` reports visibility; `set_revealed(bool)` changes it and
`toggle_visibility()` toggles it. Input starts hidden, toggling preserves its value
and selection, and clearing through `value` or the input masks it again. On iOS,
the eye is associated with its input so `keyboard.install()` keeps the active
field's keyboard open; toggling an inactive field does not focus it.
Only the iOS/Android adapters change native masking; the dummy backend exercises
state and callbacks. No Qt or consuming application modules are imported. Hosts
own persistence, credential validation, background privacy and disposal policy.

## Markdown callouts

Hosts can pass `callouts=True` to `markdown_body` or `markdown_preview` to
render markers such as `[!NOTE]` in a blockquote's first paragraph as titled
panels. A `+` or `-` suffix makes the panel expandable, starting open or
closed respectively. The full preview supplies panel styles. Both functions
preserve the original Markdown.

## Host-supplied Markdown images

Host-supplied Markdown image failures retain the escaped alt label and display
an inline reason. Missing files, access failures, invalid images and size/budget
errors use readable messages; returning `None` reports an unavailable, unsupported
or disallowed path. No resource callback still renders the alt label alone.

`markdown_body` and `markdown_preview` accept optional `image_source(target)`.
Both also accept an explicit `limits=MarkdownPreviewLimits(...)` profile. Its
positive integer fields bound UTF-8 source bytes (`source_bytes`), final renderer
HTML (`html_bytes`, for `markdown_preview`) and encoded image markup
(`image_html_bytes`). The defaults are 1 MiB, 24 MiB and 22 MiB; when no profile
is supplied, the historical 2 MiB HTML bound still applies without an image
source. `lazy_images=True` requests lazy loading and asynchronous image decoding;
it does not change byte accounting or guarantee a device memory ceiling. Hosts
own larger profiles and any additional bounds after decorating the output.
The callback returns `(mime_type, bytes)` or `None`; it owns path resolution,
permissions, revision checks and I/O. The renderer never fetches images itself.
PNG, JPEG, WebP and GIF up to 8 MiB are embedded as data URIs; `OSError`/`ValueError`
and unsupported data show escaped alt text with a failure reason. Hosts must validate raster
content and bound their total I/O. An opted-in preview allows only `data:` image
sources and has a 24 MiB output limit; the default inert preview keeps its 2 MiB
limit and alt-text-only images. Image markup is bounded to 22 MiB per body.

With an image source, `![[relative/image.webp]]` is parsed as an image embed.
The reusable `embedded_image` and `wiki_image` helpers allow formatted editors to
apply the same image policy without loading an application module. Wiki parsing
is opt-in; code spans, fenced code and escaped embeds remain literal.

The default `MarkdownWikiView` renderer uses
`commonUtils.formats.markdown.image_sources.local_image_source(document, root)` for page-relative local
images within the documentation root. A custom `render` callback keeps its old
arguments unless `image_source_factory(document, root)` is explicitly supplied;
then the renderer also receives the per-page `image_source` keyword. Logistics'
Documentation reader opts in through this factory as well.

`commonUtils.formats.markdown.image_sources.folder_image_source(provider, document)` supplies the bounded
shared resolver for folder-backed native readers/editors. It accepts a rooted
provider with `relative`, `entry` and `open` methods; paths resolve relative to
the document's provider key. All reads stay behind that provider, with revision
and access rechecks (including cached resources), no plaintext image files, an
8 MiB/16 megapixel per-image limit and a 16 MiB per-render byte budget. Hosts can
override only the aggregate budget with positive integer `max_total_bytes`;
each new source receives its own budget. Encoded
spaces, `#` and percent signs are decoded only in the URL path. Network URLs,
absolute paths, root escapes and linked local files are rejected. PNG/JPEG/WebP
use the existing header probe; GIF uses the complete bounded container probe.
Animated WebP remains unsupported by this resolver.

GIF bytes are embedded unchanged, letting iOS/Android WebViews play all frames
in preview and formatted editing. Native image markup caps widths at its content
container. Wiki-style `![[image.gif|400]]`, `![Caption|400](../../../../../ui/native/image.gif)` and numeric
Markdown alt labels support pixel widths; `400x200` also supplies a height.
Explicit dimensions scale together when capped; width-only hints preserve the
intrinsic aspect ratio. Invalid hints remain ordinary alt text. Hosts retain
source syntax when serializing edits; animation never writes Markdown or files.

### Search input delay

`event_loop.DebouncedCallback(callback)` coalesces native text edits on the app
event loop and invokes the callback after 300 ms without another edit. `cancel()`
retires a pending callback. Native browser filename search delays both filtering
and recursive scanning; editing cancels the previous scan immediately.

`EditorSearch.document_changed()` invalidates its current span and schedules a
recount only while Find is visible, using that same quiet period. Explicit match
navigation applies the current query immediately and cancels a pending recount.
Counts stop at 5,000 matches and show `5000+` beyond that; replacement operations
still apply to the complete document. Hosts call `EditorSearch.dispose()` before
retiring the native editor so delayed callbacks cannot read a closed control.

## Offline speech and private WebViews

`speech.NativeSpeech(loop)` selects the installed Toga backend, enumerates usable
offline voices and implements the engine contract in `runtime.speech`. Android
progress delivery uses `android/io/github/ispaure/commonutils/SpeechListener.java`;
include the shared native Java root when building. The listener carries opaque
utterance tokens and ranges, not source text or document names. Disposal detaches
native callbacks and suppresses queued deliveries. System media controls, audio
session/privacy policy and document title publication remain consumer-owned.
`voice_for_language(language, preferred='')` chooses a matching offered voice,
preserving a compatible preference, or returns an empty string when none is
installed. An empty language uses the preferred/system default voice. iOS uses
the system’s default language rather than forcing English. Text detection stays
with the caller through `runtime.speech_language`.

`private_webview.PrivateWebView(max_html_bytes=..., **toga_options)` creates a
nonpersistent WKWebView on iOS or a cache-disabled Android WebView. Backend
selection follows Toga's factory. `private_webview_supported()` reports those
supported backends. `set_content` checks encoded UTF-8 bytes before entering Toga. The Android
private backend loads directly with `loadDataWithBaseURL`, including caller limits
above 2 MiB, instead of Toga's plaintext large-content cache. Android sends a page's
console to the system log, so `silenced(html)` puts the `SILENCE` script first in
`<head>`, before the page's own policy and scripts. That script replaces the console
methods with no-ops and stops uncaught errors and rejections from being reported. A bounded, owned
completion task checks a unique inert document marker because Android can omit
its native completion callback for memory-loaded pages. Reload/disposal cancels
the task; a replaced document cannot publish a stale completion. Completion
handlers retain Toga's idempotent event contract.
`clear_private_content()` retires callbacks, clears the live document and disposes
the native view idempotently. Unsupported backends fail closed. Callers choose
HTML byte limits and supply navigation, resource and credential-validity policy.
The component does not sanitize HTML or authorize arbitrary URLs. It does not
install screenshot/recording protection, obscure app-switcher previews or stop
speech when the app backgrounds. Those are consumer window/session policies.
The Android configuration disables WebView debugging process-wide; account for
that effect when embedding ordinary and private views in one host.

For playback authorization, set `SpeechSession.can_speak` to the host's current
document/session guard; its default permits playback. Retiring a document should
stop or dispose its session explicitly. `stop()` invalidates utterance tokens and
clears retained text while permitting reuse; `dispose()` also closes the engine
and detaches session callbacks. Neither substitutes for a host background/privacy
transition. See [portable and Qt playback](../readers/readers.md#portable-playback-and-the-qt-adapter).

Consumer host regressions and mocked native disposal cover these adapters.
Physical speech, WebView storage behavior and platform accessibility still need
native-device validation after a backend upgrade.

## Native draw acknowledgement

`ui.native.draw_ready.wait_for_draw(widget, timeout=.5)` waits for a native draw
acknowledgement and returns a Boolean. `False` means timeout or an unsupported
backend, never proof that pixels appeared. Timeout and cancellation remove the
native listener; queued acknowledgements cannot complete a retired wait. Hosts
must recheck route, document and privacy lifetime after awaiting it.

Android hosts compile `ui/native/android`, including `DrawReady.java`. UIKit uses
a temporary noninteractive view. No file-opening or application state is inspected.

## UIKit property setters

Rubicon treats `native.name = value` as a property only when the class
publishes the property or a getter named `name`. On iOS, UIView's `hidden`,
`opaque`, `multipleTouchEnabled` and `exclusiveTouch` have neither (their
getters are `isHidden` and so on), so the assignment silently becomes a Python
attribute and UIKit never sees it; reading `native.hidden` back returns that
Python value or raises. Simulator read-backs showed this for UIView and
UILabel, while `userInteractionEnabled`, `enabled`, `scrollEnabled`, CALayer
`hidden` and scroll-edge-effect `hidden` were applied.

`ui.native.objc_properties.set_native(native, name, value)` calls `setName:`
instead. `set_hidden(native, hidden=True)` and `is_hidden(native)` (through
`isHidden`) cover visibility, and `hide_scroll_edge_effects(scroll_view)` hides
the iOS 26 top and bottom scroll-edge effects where UIKit has them. Host tests
use fakes that, like Rubicon, ignore a plain `hidden` assignment.

## Keyboard dismissal

`ui.native.keyboard.install(window)` installs an iOS observer gesture and returns
a `KeyboardDismissal` (or `None` on other backends). Retain it for the window and
call `dispose()` when retiring it. Outside taps dismiss without consuming the
original touch; editable text controls and WebViews retain selection behavior.
The active password field's eye button is also excluded, including touches on
its icon subviews, so showing or hiding a password does not end editing.

`SearchDismissal(search_widget)` owns one Android outside-touch listener.
Call `bind(roots)` with explicit Toga subtrees when controls are added; retained
controls are not rebound. Text inputs are excluded. `dispose()` makes installed
callbacks inert without retaining every bound row. These helpers do not decide
which toolbars, status fields or editor controls should collapse for the IME.

Hardware-keyboard shortcuts for focused native views live in
`ui.native.key_commands`; see [key commands](input.md#hardware-key-commands).

## Pinch text sizing

`ui.native.text_size.TextSizeBinding(widget, loop=..., get_size=..., save_size=...,
changed=..., active=..., alive=..., minimum=12, maximum=32, web=False, ...)`
installs native pinch recognition through `install()`. Call `attach_load()` for a
WebView, `apply(size)` for settings changes and `dispose()` when retiring a binding.
Native text and existing WebView DOMs update without replacing document content.

Gestures preview a clamped size, save once on completion and restore the current
size on cancellation. `changed()` lets a host refresh related surfaces; without
it, the binding reapplies `get_size()`. `on_error(error)` handles save failures.
`active()` gates gestures and `alive()` gates all updates, including queued reflow.
`alignment()` returns a supported text alignment; `alignment_variable` names the
CSS custom property. Hosts retain format settings, privacy guards and document
ownership. The shared helper imports no application modules.

## Transitions and sliders

`ui.native.transitions.page_direction(previous, current, right_to_left=False)`
returns the page movement direction. `begin_page_slide(widget, direction,
enabled=True, duration=.22)` captures an outgoing UIKit transition;
`finish_page_slide(...)` animates replacement Android content. Call them around
content replacement. Zero direction or `enabled=False` skips animation; platform
reduced-motion/disabled-animation settings remain authoritative. The host chooses
whether E Ink or other application policy disables effects.

`ui.native.sliders.style_slider(widget, apple_color=None, palette=None,
force_ltr=False, reverse_fill=False)` paints slim tracks and circular thumbs while preserving the
widget's full touch area. The backend is resolved through the implementation's
base classes, so consumer subclasses of a native slider retain the same styling.
UIKit artwork registers light and dark image variants using the supplied colors,
so existing tracks and thumbs follow native appearance changes without freezing
the drawing context's current appearance. Supply semantic UIKit colors and Android palette roles `accent`/`border`;
defaults are neutral native colors. Direction follows the
platform unless explicitly forced. `reverse_fill=True` highlights the track from
the thumb toward the maximum end, retaining the accent thumb; it does not change
values or touch direction. Hosts using reversed values can use this for progress
from right to left. Hosts own value reversal, theme refresh
registration, reader progress and page changes.

## Surface appearance primitives

`ui.native.appearance.SurfacePainter` accepts explicit `palette(dark)`,
`apple_color(role)`, `high_contrast()`, and optional button-preparation and
post-paint callbacks. `paint(impl, SurfaceStyle(...))` applies colors, outline,
radius, content insets, optional glass and accessory tint. `batch()` coalesces
nested offscreen painting to each widget's final style. Registries of application
widgets, bar placement, theme installation and E Ink policy remain with the host.

Android templates and immutable color-state lists are cached, but every returned
drawable has independent mutable state. Replacing a background preserves content
padding. `clear_surface_caches()` supports backend replacement. `accessible_name`
sets native labels without changing visible text. `DynamicAppleColors(palette)`
retains dynamic UIKit role providers and their bridge blocks; hosts supply role
values. Neutral default colors are shared by native lists and sliders.

Portable `ui.appearance.colors` supplies `argb`, `contrast_ratio`, and
`readable_accent`. These helpers and importing the native appearance module do not
load Toga or Qt. The host chooses its palette and required contrast policies.

## Consumer-supplied icons

`icons.IconSpec` describes symbol names, fallback text, paths, circles, arcs,
filled contours and optional centered text. `IconRenderer(icons, tint_android=...)`
applies existing button icons or leading glyphs without replacing callbacks or menus.
`apply(..., preserve_layout=True)` retains layout and enabled state. The optional
Android tint callback owns palette policy; default tint follows native text colors.
`android_drawable` returns a fresh mutable drawable. Only immutable Apple symbol
pixels are cached. Applications own named artwork, accessible labels and policy.

## Native form primitives

`forms.wrap_text` uses an explicit measurement function. `fit_text` preserves
source text and caches measurements, using the native Apple font where available;
its optional `style_button` callback supplies consumer presentation.
`fit_section` accepts a `reserved_width(row)` callback for label/control rows.
`FittedLabel` refits changing status text. `disclosure`, `group_rows(surface=...)`
and `collapsible(..., style_button=..., changed=...)` build presentation without
owning preferences, validation or page routing. Group palette roles are explicit.
Collapsed controls stay alive and retain their values.

`borderless_field(widget)` removes the iOS rounded outline from a text, number
or choice field that sits in a grouped form row; the group's surface already
frames it; `group_rows` applies it through `borderless_fields(row)` to every
text, number and choice field in each row, nested ones included, so a grouped
settings form has no outlined field. `show_reset(button, stored)` shows a reset-to-default control only
while its value is stored (see
[sparse preference files](../../configuration/configuration.md#sparse-preference-files)).
The hidden control keeps its space, so the row does not shift.

`preference_reset.PreferenceReset(control, store, *keys, value=None, is_set=None,
reset=None, on_error=None)` is the reset-to-default control of one setting, for
every kind of field (switch, choice, number, slider, text). `store` has
`is_set`, `reset`, `default` and `observe`, like a `PreferenceFile`; the control
refreshes after each save through `observe`. `attach(button)` takes the app's
own icon button and applies `show_reset`. Pressing it shows the default on the
control through the control's own `on_change` handler (`set_through_handler`),
so the side effects of a tap run once, then removes the stored keys; if the
handler refuses the value, the stored choice stays. `value(default)` converts a
default the control shows differently (a label for a stored key, say);
`control_value` covers the plain cases. Settings stored another way pass
`is_set()` and `reset()` instead. `bind_preference(control, store, *keys, ...)`
records the binding on the control for the app's settings row to lay out.

## Multi-pane navigation

`ui.native.multi_pane` serves list/detail screens such as Settings that keep a
sidebar beside every page pushed from the detail.

`MultiPaneGeometry.measure(width, height, fold=None)` needs no toolkit. It
returns whether both panes show (`wide`), whether a horizontal fold stacks them
(`stacked`), the sidebar and detail widths, the fold gaps and the stacked pane
heights. Without a fold, a window at least 640 wide shows both panes and the
sidebar takes 32 % of the width, kept between 240 and 320. A vertical fold puts
the sidebar on its leading side when both halves are at least 240 wide. Pass
other thresholds as keyword arguments.

`PersistentSidebar(sidebar, root, fit=None)` (Toga) moves one retained sidebar
between the root pane box and pushed pages. `mount(panel, geometry)` puts it
first in a page and arranges the page beside it. On a native Back, call
`prepare_return(revealed_panel, outgoing_size=(width, height))` before the
animation starts: it mounts the sidebar in the page being revealed, refits that
page through `fit(panel, geometry)` and lays it out at once (`layout_now`), so
the page slides in at its final width and position instead of full width. The
outgoing page keeps a placeholder of the sidebar's size while it slides away;
call `finish_return()` when the animation ends or is cancelled. Until then
`returning` names the revealed page, and `mount` leaves the sidebar there even
when a layout pass during the slide still asks for the outgoing page (UIKit
lists that page on top until the pop ends); hosts that pick a panel from their
route stack should prefer `returning`. `layout_now(widget)` applies the page's
native frames before sizing scroll content, so each scroll view's content is
laid out at the new width rather than the previous one. The host owns its
routes, selection and the navigation delegate that reports the Back.

## Retained native bars

`bars.apple_bar_group` mounts existing controls in a constrained UIKit group;
`native_control` prepares each control, and the caller retains the returned item.
`apple_bar_separator` creates fixed spacing. `apple_bar_title` centers a truncated
label relative to its window (or explicit `reference`), with an explicit color.
Only action groups in the same row constrain title width. `android_bar` returns
(root, title, status), mounting controls returned by `native_control` and reserving
title clearance for the actual leading and trailing control counts, using logical
start/end margins so right-to-left layouts retain the same allocation.
`android_title_insets` retains a title touch target while bounding a scrollable
trailing action group on narrow displays. Hosts retain controls and own routes, privacy, status
messages, fullscreen behavior, release and window/app assignment.

## Desktop-native message boxes

`ui.native` is a regular lazy package. Its `display_msg_box_ok` and
`display_msg_box_ok_cancel` wrappers import `ui.native.dialogs` only when called.
That module owns desktop platform dispatch; explicitly imported Toga adapters
remain separate. No neighboring-file loader, synthetic module or standalone
namespace alias is needed. See [UI backend selection](../ui.md#backends-and-diagnostics).


The canonical wiki-image rule and `image_targets(text)` live in
`formats.markdown.images`; the native renderer continues to expose `wiki_image`
for existing formatted-editor callers. `image_targets` includes CommonMark inline
and reference images plus wiki embeds, excludes code/escaped syntax, and returns
unique encoded destinations in document order. Wiki image tokens retain exact
source spelling in `token.meta['wiki_source']` for lossless protected DOM markup.
Image markup caps width at the containing block and uses automatic height with
middle alignment so inline baseline descent does not add excess space below it.

`folder_image_source(provider, document, root=library_root)` opts into library
resolution: note-relative, root-relative, then common `Attachments`, `Assets` and
`Images` folders (and lowercase variants) for bare filenames. First match wins.
Explicit `./`/`../` paths remain relative; hidden paths and escapes outside the
supplied library root are rejected. Resolution probes bounded candidates through
`entry` and never performs recursive listing. Omitting `root` retains strict
note-relative provider resolution.

## Inline document HTML

`ui.native.inline_html.set_inline_html(view, root_url, content)` loads fully
inlined documents through the view's existing `set_content` method. On iOS,
synthetic HTTP(S) roots ending in `.invalid` use an `app-document` origin while
keeping the authority, path, query and fragment. Keep the original routing
identifier in document link/bridge metadata; only the native content base changes.
Other backends, actual web origins and blank roots keep their existing behavior.

The helper keeps ordinary/private view validation, byte bounds, data stores and
navigation guards. Hosts still own navigation decisions, asset embedding and
document retirement. It installs no URL scheme handler; use it for inline assets.
