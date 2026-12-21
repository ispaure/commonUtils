# Invites, QR codes and activation

## Links and web pages

`InviteLinks(scheme, web="", *, tagged=True)` describes one app's invite
grammar. `scheme` is the app's URL scheme. `web` is its invite page, for
example the `online.invite_web` setting; without it, the native link is shared.

- `wrap(link, online_token=None)` returns the link to share. Tagged pages put
  `o<relay token>` or `l<base64url link>` after `#`. With `tagged=False` the
  page carries the untagged base64url link that earlier Yasashii builds share.
- `unwrap(value)` and `activated(url)` return `("online", token)` or
  `("link", native_link)`. Every form is accepted: tagged, untagged,
  `<scheme>://invite/#<token>` and the page URL. Page tokens must be canonical
  base64url; other hosts and paths are rejected.
- `find(text, scanned=False)` returns exactly one invite link from pasted text,
  or None when the text holds no link. A scanned QR code must be a link alone.

`RoomInvites(scheme, web, *, text=InviteText(app, room), endpoint=private_endpoint)`
adds a standard grammar:

| Invite | Native link |
| --- | --- |
| `LanInvite(address, port, key=None)` | `<scheme>://join/<ip>:<port>[#<key>]` |
| `NearbyInvite(room, key)` | `<scheme>://nearby/<16 hex>#<key>` |
| `RelayInvite` (16-byte secret) | `<scheme>://online/v3/<64-char token>` |
| `RelayInvite` (32-byte secret) | `<scheme>://online/v2/<107-char token>`; with `certificate`, the original full-certificate link |

`parse(value, *, scanned=False, invite_only=False)` also accepts a bare
`ip:port` for manual entry. `endpoint(address, port, bind=False)` decides which
addresses are allowed and raises `ValueError`; the default allows private IPv4
only. `InviteText` supplies the messages in the app's name and room noun.

An app with its own link grammar can use `InviteLinks` alone and parse the
native link itself.

## QR codes

`qr_png(text, style=PLAIN)` renders a PNG with segno. `QRStyle(dark, light,
finder_dark=None, alignment_dark=None, error="M", scale=8, border=4,
rounded=False)` colours the modules. Opt in to `rounded=True` with six-digit
RGB colours for rounded data and finder marks with an ink gradient. The
renderer keeps timing and alignment marks square, keeps a blank border of at
least four modules, and preserves the invite text. Themes can supply
`ink_at(x, y)` in normalised coordinates, `corner_inks` in top-left, top-right,
bottom-left order, and a `QRBadge` for a small mark over data cells. Use strong
contrast and test both short and long payloads at display size. The shared iOS
and Android scanners retry an unreadable frame with inverted luminance.
Validate the scanned result before connecting.

Rounded QR styles join adjacent modules. `qr_frames(text, style)` supplies PNG frames that animate only the badge when the style includes one. Hosts can keep the still `qr_png` when Reduce Motion is enabled.

## Opening invite links

Call `activation.listen(handler)` once the app can join; `handler(url)` may be a
coroutine function. A link that opens the app before then is kept until a
handler is registered. On iOS, start the app with
`activation_ios.CUInviteAppDelegate` (see [generated projects](native-builds.md));
on Android, the shared `InviteActivity` forwards the intent. Parse the URL with
`InviteLinks.activated` or `RoomInvites.activated`, and stop listening with
`listen(None)`.

[Room connections](rooms.md)
