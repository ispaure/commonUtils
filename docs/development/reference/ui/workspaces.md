# Workspaces and shared presentation

## Reusable docking workspaces

`commonUtils.ui.workspaces.workspace.Workspace` owns dockable tabs, full-window dragging,
left/right splits, grouped tab headers, transfer between compatible workspaces,
and cooperative closing. It imports no Logistics features. Supply a factory
returning a QWidget, optionally exposing `view_title`, `title_changed`,
`prepare_close()` and an `idle` signal. A view may set `can_retire` to retain its
worker owners while its visible tab disappears immediately.
Views may opt into file/type icons with the `workspace_show_icon` Qt property;
the workspace follows their windowIconChanged signal in single and grouped headers.
Hovering a single or grouped tab shows its title followed by the view's
`workspace_tab_tooltip` Qt property, or else the first descendant widget's, so a
view can show context such as storage location without spending a row on it.
Workspace and scoped editor tabs use the same neutral × tool button to the right
of the title. New-tab + remains at the end of the tab strip or header.

Set `allow_new_tabs=False` for externally created documents and
`keep_one_tab=True` to protect the final attached browser tab; floating panes can
still close. `dock_group` restricts transfers to compatible hosts. Override
`reveal_for_drop(global_point)` if dragging should reveal an application-specific
hidden destination. Window dragging and drop placement stay generic; feature
selection, dirty-document prompts and retained original window ownership belong
to the application. `document_host.py` supplies optional hosting and original
window lookup for reusable readers that also work standalone.

Hosted reader close buttons and delayed worker callbacks should use
`document_host.close_document(window)`: embedded documents receive their own
close event and retain save/cancel decisions; independent windows close normally.
Views with no document-close veto may opt into `close_in_background = True` to
remove their workspace tab immediately, before cooperative shutdown begins.
Their owners stay alive until `prepare_close()` succeeds after an `idle` signal.


## Operations for workspace hosts

| Intent | Public operation |
| --- | --- |
| Select a local dock | `workspace.activate_tab(dock)` selects it without raising or activating the containing window. It returns whether the dock is active. |
| Read current ownership | `dock.workspace` identifies the current owner. `workspace.active_view` identifies the selected view in that owner. Observe `owner_changed` after a transfer and `active_changed` after selection. |
| Configure the empty state | `workspace.set_empty_content(message_or_widget)` keeps the native docking target and transfers widget ownership to it. `workspace.empty_content` gives access to the current content. |
| Close a tab | `workspace.request_tab_close(dock)` returns a cooperative close outcome. Hosted documents keep using `document_host.close_document(window)` when the document owns its close event. |
| Move a tab or group | Call `destination.adopt(dock)` or `destination.adopt_group(docks)` and check the Boolean result. `return_to_main(dock)` handles explicit docking back. |
| Check window shutdown | `workspace.closing` reports the committed shutdown phase. Use the close outcome and idle signals for pending tab decisions. |

Existing activation, empty target, and closing internals remain available to
older callers. Native floating under `policy=None` remains supported alongside
policy-managed detached containers.

## Desktop tab presentation

Empty, single and grouped headers use the primary profile. The default strip
is 32 logical pixels with 26 px close, new and return buttons. Grouped tabs
have bounded, content-aware widths and scroll when the available strip is too
narrow. Titles are centered, with close controls at the trailing edge of their
tabs. The new-tab button stays at the trailing edge of the strip. Tab strips
grow to fit larger fonts, and a policy's `header_height` sets a minimum.

A detached container may use its native title for a single tab. A view can
provide a `workspace_controls` layout for local new-tab and return buttons.
Views without a layout retain a header when needed for the local new-tab
command. A view can publish safe resource identity as `workspace_tab_tooltip`
and unsaved state as the boolean `workspace_tab_dirty` property. The workspace
uses a fixed-size dirty marker and keeps the detached caption up to date.
See [scoped tabs](scoped_tabs.md) for nested groups.

The native dock-tab adapter reads Qt's opaque tab data and matches it to live
dock identities. Its lookup tables are local to one reconciliation or hit
test, so recreated bars and transferred docks use the current layout. Unknown
tab data is skipped. Recheck native dock mapping when changing the Qt or
Shiboken version.


A host can set `WorkspacePolicy.split_pane_width` to opt into width-aware
horizontal splits. This is a logical-pixel readability floor per pane. The
workspace also accounts for each view's minimum hint and the split dividers.
When the existing partition outgrows the available width, the same docks
share a tab strip. The split returns with a 24 px margin to avoid toggling
during small resizes. In-strip reordering updates order within each remembered
group. New and transferred tabs join their anchor group. An empty group is
discarded. The checkpoint captures the intended split and selected tabs.

## Close decisions and retirement

Use `WorkspacePolicy.minimum_main_tabs` and `minimum_detached_tabs` to set the
two container minima. The legacy `keep_one_tab` argument protects the main
workspace. `allow_detach`, `allow_last_tab_detach`, `placements`, `max_tabs`
and `max_groups` govern transfers. `allow_new_tabs` governs the new-tab
command. The single-tab visibility settings and `header_height` govern the
header. The default `close_strategy="view"` honors background retirement.
Use `"visible"` to keep a pending workspace dock attached.

A view with unsaved data implements `preflight_close()` and returns a
`document_host.CloseOutcome`. Keep the view, buffer, selection and workers
available when another tab can still veto. Save may write to storage during
preflight. Discard takes effect after all user decisions succeed. A view can
implement `finish_close_decision()` for fallible storage work at that point.
An optional `close_revision()` returns an equality-comparable draft revision
so edits made during a pending close invalidate earlier approval.

`Workspace.request_tab_close(dock)` and `request_window_close()` return
`ACCEPTED`, `VETOED` or `PENDING`. A successful preflight calls the view's
`commit_close()`, or its legacy `prepare_close()`. The latter returns true when
the view can be disposed. A pending view emits `idle` after progress and
retains its resources until its owner can finish. The shutdown entry point
`Workspace.prepare_close()` includes detached workspaces and retiring docks.
A move publishes `owner_changed` at transfer commit. Docking hides carry no
close decision.

A hosted document keeps its native close handler. During commit it can use
`document_host.close_is_approved(self)` to consume the preceding decision
without prompting again. A document whose native close can only wait for work
may declare `close_without_veto = True`. An external document with only a
veto-capable native handler must decide first at commit. With two such
handlers the host retains all tabs and asks for individual close. Implementing
`preflight_close()` enables coordinated close for those documents.

## Split layout planning

`workspace_layout.split_at` captures tab order, active tabs and visible geometry
before removing any docks. Private `_TabGroup` and `_Split` records distinguish
tab leaves from spatial partitions. Planning preserves vertical partitions,
flattens adjacent splits on the same axis and retains registration order when
geometry is unavailable. Qt application then builds the split skeleton, resizes
it and restores tab groups/activation in that order. This is an internal layout
representation; transfer approval, rollback and cooperative closing stay with
`Workspace`.

### Moving several docks

Call `destination.adopt_group(docks, placement=..., anchor=...)` with live
docks from one other workspace. It checks the combined tab count, dock group
and last-tab policy before moving any widget. A side drop places the incoming
split tree beside the target group. A center drop combines its active group
with the target tabs. An explicit `before=True` or `False` places that group
immediately before or after the anchor. An empty destination takes the source
layout. Qt sizes these groups to fit the receiving window.

A successful transfer keeps the same docks, views and worker owners. It
publishes the new owners after arranging the entire layout, then schedules
cleanup of the emptied source. A rejected transfer returns `False`. A layout
failure restores both owners' tab lists, selection and Qt layout state before
returning. Native title-bar drops and **Dock back to main window** use this
operation for all tabs in the detached container.

## Passive archive contents

See [Passive archive contents](archive_view/archive_view.md).

## Shared document and navigation contracts

Optional `document_host` routing embeds a reader/editor in its application's host
or opens it standalone. `request_document_close(window)` returns CloseOutcome:
ACCEPTED, VETOED or PENDING. Owners may implement request_close and an idle signal;
they handle unsaved prompts and asynchronous retirement themselves. A host must
retain pending owners and retry after idle rather than inspect private fields.

`outline.OutlineEntry(id, label, target, depth=0)` carries an opaque navigation
target. OutlineList and OutlineTree populate navigation widgets with set_entries;
items_by_id retains stable selection handles. They provide no filesystem actions.

Reader chrome supplies reading_spin and show_reader_popup with caller-selected
ranges, callbacks and alignment. text_commands.wrap_selection provides one undo
step and UTF-16 cursor accounting with explicit selection/format policy.
entry_views provides selection and sorting mechanics without path semantics.

## Shared result presentation

NotificationCenter retains bounded Notice events, deduplicates IDs and tracks
acknowledgement. Toast renders plain text and an optional details action for a
bounded interval. Applications choose native delivery, event IDs, destination
badges and persistence; these widgets never decide whether an operation is safe.

ResultWorker captures callback result/error under noninteractive logging. Owners
consume them after finished and retain workers until retirement. Cancellation
boundaries and error formatting can be supplied by the caller. Operation retains
its completed signal; use OperationProgress for finish-safe delivery
with progress and cancellation controls.

Workspace tab bars use horizontal dragging to reorder panes. Drag outside the
tab bar to detach and move the whole pane, then drop to tabify or split. The
workspace keeps its dock order synchronized with native tab order so indexed
close actions and document lists refer to the visible tab.


Floating `WorkspaceDock` panes use regular native window flags, including
minimize/maximize controls and no transient parent. The inner tab header still
supports dragging and double-click reattachment. Their cooperative close handler
and `WA_QuitOnClose=False` preserve the document/worker lifecycle.


## Reader menus and chrome

`workspace_menus.sync_native_menus(container, document)` routes an embedded
QMainWindow's menus to its host on macOS and to detached container headers on
other desktops. It refreshes after focus/reparenting settles, on window activation,
on native focus-window return after popups, and when the source menu bar changes.
A container with multiple destinations can
provide `workspace_menu_document()` to resolve its current view at refresh time;
return None to restore its base menus. Menu refresh does not activate a window or
move keyboard focus. Original actions and document callbacks remain authoritative.
Refreshes read the native-menu choice from the installed menu policy, which
rereads the saved setting every 500 ms, instead of reading the settings file on
every focus change.
Hosts may set `workspace_publish_menus=True` to publish attached views in the
window header on Windows/Linux as well, hiding the embedded source bar. Optional
`workspace_menu_actions` are prepended without duplicating identical QAction
instances, so application navigation remains present across document contexts.
Call `workspace_menus.use_tab_menu(document)` after building its menu to keep
it in the document pane on Windows and Linux, including during docking and
tab transfers. Each visible pane then displays its own actions.
The `workspace_menu_document()` provider is authoritative during immediate and
deferred publication, preventing inactive workspaces from replacing active menus.
On macOS, switching action sets recreates the native menu-bar mapping, including
after documents are created inside a tab's + menu tracking loop. Refreshes of the
same action set retain that mapping.
After publishing a changed context, the focused Cocoa host also invalidates
AppKit's displayed menu bar. Native menu contents can otherwise be correct while
macOS continues drawing the prior context until the bar is clicked. The redraw
briefly toggles application menu-bar visibility off/on synchronously; it preserves
intentionally hidden bars and does not change window focus or auto-hide settings.
macOS can briefly hide and redisplay the Dock during this visibility refresh.
Unchanged widget-focus refreshes do not repeat that redraw.

Desktop readers can reuse `commonUtils.ui.readers.reader_menus.ReaderMenus` for
File/Edit/View/Navigate menus and platform-standard shortcuts. The caller supplies
callbacks and adds format-specific navigation actions. `RecentFiles` stores up
to 40 canonical paths atomically under `commonUtils/Cache/Readers/recent.json`;
menus show at most 12 existing files matching the reader's suffixes. Pass a
custom history object/path for an isolated application or tests. The history
stores paths only, and a read/write failure does not prevent reading a file.

`commonUtils.ui.readers.reader_chrome` provides presentation shared by separate readers:
`reader_button` builds consistently sized, keyboard-accessible controls that
show only hover and pressed states; `plain_menu_button` gives a row's menu
button the same plain look without a drop-down arrow; `plain_picker` draws a
row's mode picker as text and its chevron, without a field frame;
`ReaderLabel` elides long titles/status visually while retaining full text and a
tooltip; `ReaderFullscreen(owner, action)` synchronizes the checked action and
icon with native window state and restores previous maximization. Call `toggle`
and `leave` from the reader's own commands. It does not install navigation keys
or choose content formats. Hosts can use the shared margins/spacing constants
and retain their existing widget handles.


Collapsed native dock headers explicitly hide their close/new controls as well as
reducing header height to zero. Grouped tab bars hide their New Tab button when
suppressed or retired. The active toolbar/tab strip retains the legitimate New Tab
action; hidden title-bar children must not leave stray controls during transitions.

## Drop resolution and pane retirement

`workspaces.drops.DropCoordinator` supplies the common resolve/preview/commit
path for tab and floating-window drags. Eligibility checks live Qt objects,
closing state, visible destinations, matching `dock_group`, destination tab limits
and the source's `can_move_tab` policy. Commit checks again, since a preview does
not reserve the destination. Cancelling a revealed destination restores its prior
presentation through the host-supplied callback.

`workspaces.headers.DockTabHeader` owns the single-tab header presentation.
Dock adoption/retirement remains with the workspace, including hidden views whose
workers are still busy. Scoped editor tabs reuse the header-button helper and
horizontal drop geometry while retaining their own bounded target resolution
and application close/transfer policy. A failed or cancelled drag must
retain the source pane, its document state and worker owners. Focused tests cover
compatibility, tab limits, cancellation, header ownership and close retirement;
native floating-window/menu behavior additionally requires a real Qt host.


## Document destinations

`register_document_host(host, destination='documents')` registers a weak host for
an application-defined destination. Documents may declare `document_destination`
to select it. `current_document_host(window)` resolves that document's owner;
`current_document_host(destination='name')` resolves an explicit owner. Existing
calls without an argument retain the default host. An unregistered destination
opens standalone rather than falling into another destination.

Presentation, `document_creation_scope(origin)`, open/retained checks and close
completion callbacks resolve the same destination. Hosts own records, feature
admission, session identity and navigation. Registration does not impose a feature
registry or persistence policy on consumers.

A host may return `False` from `present` to decline a transfer. In that case
`show_document` returns `None`. Capture `document_creation_scope(origin)`
before dispatching asynchronous work, enter it on GUI completion, and release
the request if the host yields `False` for a retired origin.

## Tab commands

Primary tabs resolve their containing dock at invocation. Context actions use
the clicked tab, and the focused tab group handles Control+Tab and its reverse.
The primary launcher receives the current workspace. Hosts that publish editor
Close or project/library Close shortcuts disable the overlapping workspace
binding. `workspace_tab_actions()` can supply feature-owned label and callback
pairs. The callback checks any storage permissions and resolves the resource
again when it runs.

Scoped adapters use `tab_commands.populate_scoped_menu()` with their own close
operation and the shared group controller. A bulk tab command stops at the
first refused or pending close. Native whole-window close retains its separate
preflight and retirement contract.

## Optional layout checkpoints

`persistence.workspace_topology.validate` checks the version 1 document before
any view opens. The first window is the main host. Each window has an ordered
split tree of axes and relative sizes, or a tab group with ordered view/resource
IDs, selected view and a group ID. A main window may be empty. Active group
IDs are local to their window. Identifiers are opaque 32-character hexadecimal
tokens. View IDs are unique across the snapshot. Separate views may refer to
the same resource. Use these same nodes for confined groups with the host's own
split and admission limits.

For policy-backed Qt containers, `ui.workspaces.workspace_checkpoint.capture(main,
identify)` calls the adapter with a view. Return its opaque view/resource pair for
an admitted resource or None to omit it. The adapter owns path admission, secrets,
payloads and save timing. No widget titles, tooltips or Qt state blobs enter this
format. Window placement uses a hashed screen identifier, logical DPI, available
screen rectangle and logical frame rectangle. Restoration scales work-area
fractions and clamps the frame on a remaining screen. Qt supplies logical units
at the current display scale.

`restore(main, document, open_view, detached=True)` takes an empty host and
calls `open_view(workspace, view_id, resource_id)` to obtain an admitted dock.
Resource loads can finish asynchronously inside its view. A cancelled or
unavailable open returns None. The result contains the missing view IDs so
the caller can preserve their records. Passing `detached=False` places detached
tabs in the active main group. A hidden restored host applies split proportions
when its first viewport is shown. Capture and publication belong to the main
host after completed transfers. Legacy floating QDockWidgets have no container
checkpoint adapter.
