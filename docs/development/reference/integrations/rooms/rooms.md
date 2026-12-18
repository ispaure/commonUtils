# Room connections, invites and native drivers

`commonUtils.integrations.rooms` lets a Toga app host or join a small room on
the same Wi-Fi network or hotspot, through Google Nearby, or online through a
relay. Use these modules from one owning asyncio event loop.

The app keeps its own room protocol, admission rules, seat count, wording and
relay settings. This package provides the transport, invite and native pieces
those protocols share. It holds no relay address, web host or app identity;
each app supplies them from its Build Manager settings
([relay settings](relay.md#per-app-settings)).

| Module | Use |
| --- | --- |
| `network` | Private endpoint validation, host address and hotspot selection, network change monitor |
| `discovery` | DNS-SD browse and publish (`LanDiscovery`, `FoundRoom`, `Advertisement`) for an app service type |
| `invites` | Invite links, web wrapping, QR scan and paste parsing (`InviteLinks`, `RoomInvites`) |
| `qr` | `qr_png(text, style)` with optional `QRStyle` colours |
| `camera` | `CameraViewfinder` for QR scans and photos; `apple_image_png` downscaling |
| `nearby` | `NearbyRooms` over Google Nearby with pairing-code confirmation |
| `relay`, `identity`, `stream` | Relay rooms with end-to-end TLS 1.3 and per-room host certificates |
| `config` | `RoomSettings`: relay address and invite page from build settings |
| `activation` | Deliver opened invite links to the running app |
| `relay_server`, `cloudflare/worker.js` | Self-hosted relay and a configurable Cloudflare Worker |
| `native_build` | Install the chosen native drivers and invite activation in a Briefcase project |

For the Toga host and join screens built on these modules, see
[native room screens](../../ui/native/rooms/rooms.md).

## Pages

- [Invites, QR codes and activation](invites.md)
- [Local discovery and addresses](discovery.md)
- [Relay rooms, identities and per-app settings](relay.md)
- [Native drivers and generated projects](native-builds.md)

[Integrations](../integrations.md)
