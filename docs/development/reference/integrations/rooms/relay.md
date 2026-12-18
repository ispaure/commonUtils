# Relay rooms, identities and per-app settings

## Relay rooms

`relay.RelayRoom(relay, context, invite, accept, lost, *, max_links, socket_mode=False)`
registers a room with a relay and accepts one end-to-end TLS 1.3 connection per
guest. The relay only forwards ciphertext. The guest checks the host
certificate against the invite pin before it sends the invite secret.

- `RelayInvite.issue(certificate)` creates a 64-character v3 invite (16-byte
  secret and pin). Pass `secret_size=32` to issue the 107-character form that
  earlier clients expect. `from_token` accepts both.
- `connect_online(relay, invite, *, socket_mode=False)` joins and returns an
  asyncio reader and writer, or a blocking socket.
- `accept(reader, writer)` (or `accept(socket)`) receives each guest; `lost()`
  is awaited when the relay drops the host. `close()` ends the room.
- `limit` sets the stream reader's line limit; raise it for protocols with
  larger frames. `noun` (and `app` for `connect_online`) word the errors, for
  example "lobby" and "Catcade".

`identity.create_identity(name="Room")` returns a `RoomIdentity(context,
certificate)` with a fresh P-256 key. It uses the platform key provider
(CryptoKit or the Android key generator) when the `identity` driver is
installed, otherwise the interpreter's OpenSSL. `fingerprint` is the SHA-256
certificate digest, for LAN invites that pin the host.

## Relay servers

`python -m commonUtils.integrations.rooms.relay_server --bind 0.0.0.0 --port 8443
--certificate relay.pem --key relay.key` runs a self-hosted TLS relay.
`--max-rooms` (default 128) and `--max-guests` (default 7) bound its state.

`cloudflare/worker.js` is the same relay as a Cloudflare Durable Object. Point a
deployment's `main` at it and configure it with variables:

```jsonc
{
  "main": "<path to commonUtils>/integrations/rooms/cloudflare/worker.js",
  "durable_objects": {"bindings": [{"name": "ROOMS", "class_name": "RelayRoom"}]},
  "ratelimits": [{"name": "CONNECTIONS", "namespace_id": "<id>", "simple": {"limit": 60, "period": 60}}],
  "vars": {
    "INVITE_PAGES": [{"path": "/j", "scheme": "myapp", "app": "My App",
                      "colors": {"background": "#fff7fc", "button": "#7b3fb0"}}],
    "ANDROID_APPS": [{"package": "com.example.myapp", "fingerprints": ["AA:BB:…"]}]
  }
}
```

Each invite page serves `<path>` and `<path>.js`, opening `<scheme>://invite/#…`.
Optional page fields are `title`, `description`, `paste`, `local` and the
colours `background`, `ink`, `button`, `buttonInk`, `darkBackground`,
`darkInk` and `headingFont`. Invalid entries are skipped and unsafe colours
fall back to defaults. `ANDROID_APPS` produces `/.well-known/assetlinks.json`.
Keep the deployment file with the app that owns the relay.

## Per-app settings

Relay addresses and invite pages belong to each app, never to this package.
Declare them in the app's `build-project.json` settings:

| Setting | Example |
| --- | --- |
| `online.relay_address` | `wss://relay.example` or `relay.example:8443` |
| `online.invite_web` | `https://relay.example/j` |

At build time, write them into the package:

```python
from commonUtils.integrations.rooms.config import build_room_settings, write_room_settings

settings = build_room_settings(project_settings, relay_variable="MYAPP_ONLINE_RELAY")
write_room_settings(package_folder, settings)  # online_relay.json
```

At run time, `load_room_settings("myapp", relay_variable=…, web_variable=…)`
reads the packaged `online_relay.json`; from a checkout it falls back to the
defaults in the nearest `build-project.json`. The environment variables
override either source. `RoomSettings.relay` is the `RelayEndpoint` (None when
online play is not configured), `invite_prefix` the page prefix and
`invite_route` the `(host, path)` an Android app verifies.

[Room connections](rooms.md)
