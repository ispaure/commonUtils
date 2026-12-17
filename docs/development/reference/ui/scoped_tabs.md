# Project-confined tab gestures

`ScopedTabBar(group, boundary, groups, move_tab)` provides internal moves for
QTabWidgets without registering them with the application workspace drag system.
The host supplies the live group list, placement validator and move callback.
It owns document identity, save decisions and cooperative shutdown. The callback receives the view, target
group, placement (`left`, `tabs`, `right`) and insertion index. Header drops reorder
or insert; content drops use the same quarter/center/quarter geometry as Workspace.
Drops outside the boundary and Escape cancel. No gesture creates a native window.
Keep QTabWidget's built-in movable mode disabled when using this bar.

The bar observes application mouse events only during an armed tab gesture.
Moves/releases delivered to another child widget still finish the originating
gesture once, using global coordinates translated to the source bar. Normal
clicks keep Qt's tab selection behavior. Preview targets continue updating after
the drag threshold is crossed, including when the pointer returns near its start.
Escape, hiding the source/boundary, window deactivation, or movement without the
left button clears the observer and preview. Release revalidates the live target
with the host's optional `can_move` callback before calling `move_tab`.

Workspace keeps a single header if hiding it would remove the only new-tab control
(a view without `workspace_controls`). Views with a controls layout can continue
hiding their detached single header. Buttons resolve the current dock owner at
click time. Tab reordering now emits `tabs_changed` for host persistence.

An optional `can_move(view, target, placement, index)` callback suppresses invalid
snap previews. The complete header strip accepts insertion, including its empty
space. Preview bands belong to tab widgets, never to the boundary QSplitter:
Qt automatically registers direct QWidget children as panes. Cancellation reparents
the preview to its source before a move can dispose of the target group.

Header previews animate tabs around the insertion point without moving the actual
pages until release. The optional `external_drop(event, group, slot, commit)`
callback lets a host accept copy drops on its header. On preview calls, validate
the drag and return its eligibility without changing files or tabs. On commit,
open the item at the zero-based boundary in the target group's current tab order.


The secondary profile uses a 26 logical pixel strip, 22 px close targets and
a 14 px icon canvas at the default font size. Tabs show their whole title while
the group has room. Once the row is full, `tab_metrics.fair_width` lets short
titles keep their width and has the longest share what remains, never below
`SECONDARY_TABS.maximum_width`. Qt may then shrink and elide them further, then scroll.
A group resize lays the tabs out again. It grows with the font and keeps
the same height as tabs open or close. Set `workspace_tab_tooltip` and
`workspace_tab_dirty` on the view. Call `refresh_tab_details(index)` after an
identity or dirty-state change. When a host moves a view into another group,
the new tab reads those properties again.

## Scoped group controller

Import `ScopedGroups` from `ui.workspaces.scoped_groups` within the commonUtils
namespace. Construct it with the horizontal splitter, a factory for identically
sized tab widgets, a `publish(group)` callback and a `movable(view)` predicate.
Connect the scoped bar to `can_move` and `move`. The controller keeps the
ordered `groups` and the `active` group. It observes each group's current page
and focus within the splitter. The default group limit is three.

Internal header moves receive the final index after accounting for removal of
the moving tab. External copy drops receive a boundary in the original order.
A same-group reorder keeps its selected widget. An external open can request
`select=True` to select the reordered page. A cross-group move selects the
incoming view. An unchanged order returns false during preview and release.

A side drop repositions a one-page column with its current width, or divides
the target column between two groups after allowing for the new handle. In a
visible multi-column layout the target must fit both minimum widths. A first
split may grow the layout to its minimum. A merge keeps the receiving group's
selection and gives it the removed group's width and handle. The left neighbor
receives a closed column, or the right neighbor for the first column. Removing
the last page retains one empty group. The host supplies its empty screen.

Use `transferred(view, group)` to update the document's group record before
activation. Hosts that share buffers may supply `duplicate(view, target)`
together with `release_duplicate(view, survivor)`. Return the target's existing
view only when it is safe to discard the extra view synchronously. Other hosts
keep each document pane and its resources throughout a move. A completed move
calls `publish` once after order, selection, focus and records agree. Adapters
can consult `changing` to suppress their own intermediate layout notifications.

The host decides whether a document can close and keeps pending workers alive.
After the document accepts close, remove the page and call `prune()` inside
`changing_layout()`, then activate the surviving group.
