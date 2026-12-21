# Rooms: local-network multiplayer

`CommonRooms` lets one device host a room that others on the same Wi-Fi (or on the host's
Personal Hotspot) join by picking it in a nearby list, scanning its QR code or typing its
address. The host is the authority: guests send their moves to it, and it decides what
every device sees. `CommonRoomsUI` adds the screens. Both work on iOS 12; see
[Apple packages](apple.md) for the legacy switch.

## Set up a room

Every device of an app uses the same configuration:

```swift
let configuration = RoomConfiguration(
    serviceType: "_bobmorane._tcp",   // NSBonjourServices
    urlScheme: "bobmorane",           // CFBundleURLTypes
    appID: "bobmorane.trivia",        // only this game is admitted
    appProtocol: 1,                   // the app's own message version
    maxPlayers: 8)                    // the host included
```

Other settings: `access` (`.open`, the default, or `.inviteOnly`), `rejoinWindow`
(seconds a dropped player's seat is kept, 120 by default), `allowsLateJoin`,
`maximumMessageSize` (16 MiB by default), `capabilities` and `connectTimeout`.

### Host

```swift
let host = RoomHost(configuration: configuration, playerName: "Marc",
                    roomName: "Marc · Quiz", roomAttributes: ["rounds": "10"])
let observation = host.observe { event in
    switch event {
    case .opened(let invite): show(invite)          // nil without a local address
    case .playerJoined(let player): …
    case .message(let message): handleMove(message, from: message.seat)
    default: break
    }
}
host.open()
host.broadcast(try RoomMessage(tag: "trivia.round", value: round))
host.send(message, to: 3)
host.setPhase(.playing)
host.kick(seat: 2)
host.close()
```

`RoomHost` also offers `admission` (a check run before seating, on the room's queue),
`setRoomAttributes(_:)`, `resume()` (call on `willEnterForeground`: reopens a listener iOS
closed, on the same port with the same key), and thread-safe `roster`, `invite`, `key`
and `isOpen`.

Events: `.opened`, `.inviteChanged`, `.playerJoined`, `.playerReconnected`,
`.playerInterrupted` (seat held), `.playerLeft(player, .left | .kicked | .lost)`,
`.rosterChanged`, `.message`, `.suspended`, `.closed(error?)`.

### Guest

```swift
let guest = RoomGuest(configuration: configuration, playerName: "Léa")
let observation = guest.observe { event in … }
guest.join(invite)                 // or guest.join(listing), guest.join(endpoint:label:)
guest.send(try RoomMessage(tag: "trivia.answer", value: answer))
guest.leave()
```

Events: `.connecting(label)`, `.joined(seat:roster:)`, `.rosterChanged`, `.message`,
`.interrupted`, `.reconnected`, `.ended(reason)`. Reasons are `RoomEndReason`: `.left`,
`.closed`, `.kicked`, `.rejected(RoomRejection)`, `.unreachable`, `.lost`, `.broken`.
`resume()` retries at once after the app returns. `seat`, `roster`, `hostAddress`,
`capabilities` and `hostAppProtocol` are thread-safe snapshots.

Observers run on the callback queue given to the initializer: main by default, or the
room's own queue when it is `nil` (for low-latency streams such as emulator frames).
Release or `cancel()` the `RoomObservation` to stop them. Modern apps can read
`host.events` / `guest.events` as `AsyncStream`s instead.

### Other pieces

| Type | Use |
| --- | --- |
| `RoomInvite` | Share link `url`, shorter camera link `scanURL`, and parsers `init?(url:scheme:)` and `init?(text:scheme:)` |
| `RoomBrowser` | Nearby rooms: `start()`, `stop()`, `observe(_:)`, `excludedNames` |
| `RoomLocalAddress` | The address for invites: hotspot (`bridge*`), then Wi-Fi (`en0`), then other `en*`, private addresses first |
| `RoomQRCode` | `image(for: invite)` (UIKit) and `cgImage(for:)`, with an optional `RoomQRCodeStyle` for an app palette |
| `RoomQRScannerViewController` | Camera QR reader: `onCode`, `accepts`, `scanAgain()` |
| `RoomSeating` | The host's seat bookkeeping, usable on its own |
| `RoomLoopbackTransport` | An in-process network for tests and previews |
| `RoomMessage` | An app message: `tag`, `body`, `seat`; `init(tag:value:)` and `decode(_:)` for JSON |

Styled QR tiles join adjacent dark modules and round exposed corners. The styled renderer returns badge-only frames. The SwiftUI and UIKit host views animate the room mark while the QR modules stay fixed. Both views respect Reduce Motion.

## Screens

`RoomLobbyController` holds the lobby state for both UI kits: `playerName` (kept in
`UserDefaults` under `nameDefaultsKey`), `rooms`, `state` (`.idle`, `.opening`,
`.hosting`, `.connecting`, `.reconnecting`, `.joined`), `roster`, `invite`, `notice` (why
the last room ended) and `pendingInvite` (an invite the app opened from a URL). It
creates the `RoomHost` or `RoomGuest`; the app observes them through `onHostCreated` and
`onGuestCreated` and starts its game in `onStart` (host) or on `roster.phase` (guests).
Set `roomName`, `roomAttributes`, `advertisedAttributes`, `playerAttributes`, `admission`,
`minimumPlayers`, `canJoin` and `roomDetail` (a note beside each nearby room) to fit the
game. `RoomLobbyController.canStart(_:minimumPlayers:)` is the Start rule both UI kits use.

| Screen | SwiftUI (iOS 17) | UIKit (iOS 12) |
| --- | --- | --- |
| Whole lobby | `RoomLobbyView(model:title:)` or `RoomLobbySections` inside your own `List`, plus `.roomScanner(model)` | `RoomLobbyViewController` |
| Choose: name, host, nearby, scan, paste, address | `RoomJoinSections` | `RoomJoinViewController` |
| Host: QR code, address, players with Remove, Start | `RoomHostSections` | `RoomHostViewController` |
| Connecting, reconnecting, guest waiting room | `RoomWaitingSections` | `RoomWaitingViewController` |
| Winner or tie, then final standings | `RoomStandingsView` | `RoomStandingsViewController` |

SwiftUI screens take a `RoomLobbyModel(controller:)`, an `@Observable` mirror of the
controller. All text comes from `RoomStrings`: copy `RoomStrings.english` and replace the
fields for another language. `RoomStandings(scores:)` ranks `RoomScore`s (ties share a
rank; everyone ranked first wins); a score's optional `tiebreak` orders equal scores,
lower first, such as a quiz's total answer time. Layouts follow the available width
(`RoomLayout.sideBySideWidth`), not the device type, so iPhone, iPad, Split View and each
side of a foldable get the layout that fits.

Pass a `RoomQRCodeStyle(ink:finder:paper:)` with opaque 24-bit RGB colours to
`RoomQRCodeView(style:)`, `RoomLobbySections(qrStyle:)` or the UIKit lobby's
`init(lobby:qrStyle:)`. Choose high-contrast inks on light paper. The styled
tile keeps a four-module quiet zone inside the image and the reader retries an unreadable
camera frame with inverted luminance.

Style a larger motif with `inkAt` (normalised horizontal and vertical
coordinates) and `cornerInks` (top-left, top-right, bottom-left). An optional
`RoomQRBadge` sits in a nearby data-only area when alignment marks occupy the
centre. Badged symbols use level Q error correction. Styled views use
`scanURL`, which drops the display name and the default version marker
while keeping the address, key and application fields. Both URL forms work
with the same scanner. Test the shortest and longest invitations at the
intended display size.

## Build a game on a room

- **Rounds for everyone (trivia).** The host sends each round with `broadcast`, guests
  answer with `send`, and the host scores (for example, answer time from its own clock),
  then broadcasts the reveal and the scores. At the end it broadcasts the final
  `[RoomScore]`; every device shows `RoomStandings` from the same list.
- **Shared state (co-op jigsaw).** The host sends the picture once (a JPEG fits the
  16 MiB limit) and the board state. A guest asks for a piece (`"jigsaw.grab"`); the host
  grants the lock to one seat, relays moves to the others with the mover's `seat`
  (`RoomMessage(tag:body:seat:)`), and frees the lock on drop, on leave or on
  `.playerInterrupted`.
- **Returning players.** A guest that comes back gets its seat with `.playerReconnected`;
  send it the current state then. Set `allowsLateJoin` if new players may join mid-game.
- **Versions.** Raise `appProtocol` when the app's messages change. The admission check
  sees each guest's `appProtocol`; guests see the host's in `hostAppProtocol`.

## Wire protocol

Nothing here is Apple-only: discovery is DNS-SD/mDNS and the rest is plain TCP and JSON,
so an Android or desktop app can join the same rooms.

### Discovery

The host listens on a TCP port chosen by the system and advertises the app's service type
in the `local.` domain. The instance name is the room's name, cut to 63 bytes of UTF-8. TXT
keys: `v` (protocol version, `1`), `a` (app ID), `m` (most players) and the app's own short
values (`advertisedAttributes`).

### Invites

```
<scheme>://join/<IPv4>:<port>?v=1&n=<host player name>&k=<room key>[&<app fields>]
```

`v` is the invite format (absent means 1). `k` is 16 lowercase hex characters, random per
room. `n`, `k` and the app fields are optional. A bare `<IPv4>:<port>` is accepted too.

### Frames

TCP with Nagle off and keepalives on. Each frame is:

```
UInt32 length (big-endian, counts the envelope) | envelope
envelope = UInt8 kind | UInt8 seat | UInt16 tag length (big-endian) | tag (UTF-8) | body
```

A length of 0 or above the room's maximum (16 MiB by default) is a broken stream: close
the connection. Kind 0 is control (JSON body), kind 1 an app message (body defined by the
app). Unknown kinds and unknown control tags are ignored. `seat` is the sender: from a
guest, its own seat (the host ignores it and uses the connection's seat); from the host,
0 or the seat of the guest whose move it relays.

### Control messages

| Tag | Direction | JSON body |
| --- | --- | --- |
| `challenge` | host → guest, first | `{"protocol":1,"minProtocol":1,"app":"…","appProtocol":1,"nonce":"<32 hex>","access":"open"\|"invite","capabilities":[…]}` |
| `hello` | guest → host | `{"protocol":1,"minProtocol":1,"app":"…","appProtocol":1,"name":"…","proof":"<64 hex>"?,"resume":"<token>"?,"capabilities":[…],"attributes":{…}}` |
| `welcome` | host → guest | `{"protocol":1,"seat":1,"resume":"<32 hex>","address":"192.168.1.4"?,"capabilities":[…],"roster":{…}}` |
| `reject` | host → guest, then close | `{"code":"full"\|"started"\|"invite-required"\|"stale-invite"\|"other-game"\|"protocol"\|"custom","message":"…"?}` |
| `roster` | host → guests, on every change | `{"name":"…","phase":"lobby"\|"playing"\|"finished","maxPlayers":8,"attributes":{…},"players":[{"seat":0,"name":"…","isConnected":true,"attributes":{…},"capabilities":[…],"appProtocol":1}]}` |
| `bye` | both | `{"reason":"left"\|"kicked"\|"closed"}`: do not reconnect |

JSON keys are sorted; extra keys are ignored.

### Joining

1. The host sends `challenge` on every new connection and closes it if no `hello`
   arrives within the connect timeout (12 s).
2. The guest checks the protocol range and the app ID, then answers `hello`. With an
   invite key, `proof` is the lowercase hex HMAC-SHA256 of the UTF-8 string
   `<app ID>|<nonce>`, keyed with the UTF-8 room key.
3. The host refuses with `reject`: `protocol` when the version ranges do not overlap;
   `other-game` for another app ID; `stale-invite` for a wrong proof; `invite-required`
   in an invite-only room without proof or resume token; `started` when the game is past
   the lobby (unless late joins are allowed); `full`; or `custom` from the app's check.
4. Otherwise it seats the guest at the lowest free seat (the host is seat 0), sends
   `welcome` with a resume token, and sends the new `roster` to everyone.

Capabilities in `welcome` are the ones both sides listed.

### Leaving and coming back

- `bye` ends a seat at once: `left` from a guest, `kicked` or `closed` from the host.
- A connection that drops without `bye` is an interruption. The host marks the player
  not connected and holds the seat for the rejoin window (120 s). The guest retries every
  2 s and sends `hello` with its `resume` token, which gives back the same seat even in a
  full or started room. A new connection with a valid token replaces an old one the host
  still has.
- When iOS closes the host's listener, the host reopens it on the same port with the same
  name and key when the app returns, so invites and returning guests keep working.
- After the window, the host frees the seat and the guest stops trying.

[Apple packages](apple.md)
