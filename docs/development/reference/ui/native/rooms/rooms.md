# Native room screens

`commonUtils.ui.native.rooms` supplies Toga building blocks for host and join
screens. The app keeps its page layout, navigation, room protocol and wording;
these helpers keep the choices, order and connection behaviour consistent
across apps. Transport pieces are in
[room connections](../../../integrations/rooms/rooms.md).

## Theme and strings

`RoomTheme(button, text, panel, column, surface=None)` holds the app's widget
factories. `button(text, handler, role)` receives `"primary"`, `"choice"` or
`"quiet"`; `text(text, role)` receives `"heading"`, `"body"`, `"status"` or
`"detail"`. `panel(*widgets)` groups a choice with its description, and
`surface(view)`, when given, wraps the connecting view. The defaults are plain
Toga widgets.

`RoomStrings(room="room", rooms="rooms", …)` holds the labels.
`host_choices(nearby=False, online=False)` lists Wi-Fi, then Google Nearby and
online hosting. `join_choices(scan=True, nearby=False)` lists Scan QR code,
Paste invite, Wi-Fi and Google Nearby, in that order. Use
`with_values(**labels)` for app-specific text.

## Screens

- `choice_widgets(theme, choices, handlers)` builds one button or panel per
  `RoomChoice`; `handlers` maps each choice key to its press handler.
- `fill_rows(theme, rows, entries, select, *, detail=None)` refills a box with
  one button per `(label, value)`. `found_entries(discovery.found)` and
  `nearby_entries(nearby.found)` sort discovery results for it.
- `connecting_view(theme, message, cancel=None)` returns `(view, bar)` with a
  running progress bar and an optional Cancel button.
- `InviteCode(style)` caches the QR image for the current invite;
  `view(link, size=128, alt_text=…)` returns its `ImageView`.
  `invite_card(theme, details, code)` places details beside the code.

## Connecting

`ConnectionAttempt(theme, present, *, errors=(ValueError, OSError))` runs one
host or join operation at a time. `present(view)` shows the progress view and
returns `restore(succeeded)`, called when the attempt ends.
`await attempt.run(message, operation, cancellable=False, succeeded=None)` returns an
`Outcome(succeeded, cancelled, error)`, or None while another attempt runs.
`succeeded()` runs before `restore`, so the app can show the room first.
Exceptions outside `errors` propagate. With `cancellable=True`, the Cancel
button cancels only the operation.

`scan_invite(viewfinder, prompt, parse, *, current)` requests the camera, scans
one code and returns `parse(code)`. It returns None when the scan is dismissed
or `current()` becomes false, and raises `ValueError` when camera access is
denied.

## Results

`ranked(scores, winners)` orders `(key, score)` pairs by score, winners first
at equal scores. `result_title(winners, head_to_head=False)` names the result.
`Celebration(app, palette=None).show()` plays the winner confetti over the
window and `dismiss()` removes it; palettes take `leaves`, `seals` and
`highlight` colours. Compile `ui.native.rooms.native_build.APPLE_SOURCES` on
iOS and call `install_android_sources(java_root)` on Android. iOS skips the
burst under Reduce Motion. On other platforms `show()` does nothing.

## Sharing and settings

`ui.native.sharing.share_link(app, url, *, title, controller=None)` opens the
system share sheet (anchored for iPad) and raises `RuntimeError` when it cannot
open. `copy_text`, `clipboard_text` and `open_app_settings` cover invite paste
and permission recovery.

[Native components](../native.md)
