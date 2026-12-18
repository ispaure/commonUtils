# Local discovery and addresses

## Addresses

`network.private_endpoint(address, port, *, bind=False)` returns `(ip, port)`
for a private IPv4 address and raises `AddressError` with `.code` `"address"`
or `"port"`. `host_address(interfaces, routed)` prefers a personal hotspot
address over the default route, so a phone hosting its own hotspot advertises
the address guests can reach. `host_interfaces(platform)` lists `("lan" |
"hotspot", ip)` pairs on iOS (getifaddrs bridge interfaces) and Android
(interface names). `discovered_address(addresses)` picks the first joinable
address from a discovery result. Each helper accepts a `validate` callable for
apps with their own address policy.

`NetworkMonitor(app)` reports `(generation, IPv4Interface)` for the current
Wi-Fi or wired network. The generation changes when the path changes, so a host
can rebind or republish. iOS uses the `CURoomNetwork` path monitor; elsewhere
the host address is read on demand.

## Browse and publish

`discovery.native_discovery(app, platform, service, *, label, validate)` returns
the Bonjour (iOS) or NsdManager (Android) driver for `service`, for example
`"_myapp._tcp"`, or None on other platforms. Declare the same type in the iOS
`NSBonjourServices` list.

`LanDiscovery(driver, changed, *, found=None, text=DiscoveryText(), timeout=8,
missing_is_error=False, validate=private_endpoint, loopback=False)` owns one browse:

- `browse()` restarts it; `stop()` ignores late callbacks.
- `found` maps a service key to a `FoundRoom(name, address, port, attributes)`.
  Supply `found(name, address, port, attributes)` to build app values; raise
  `ValueError` to ignore an advertisement.
- `status` is the text to show: searching, choose, nothing found after
  `timeout` seconds, or unavailable.
- `publish(name, address, port, attributes)` advertises a room. The TXT record
  carries `ip` and each attribute; keep attributes small and never put secrets
  in them.
- Loopback rooms are skipped when listed and published, since a guest cannot
  reach them. Pass `loopback=True` to keep them, for an app whose tests host
  on `127.0.0.1`; `FoundRoom.checked(..., loopback=True)` does the same in a
  custom `found`.

`changed()` runs on the event loop after every visible change.

[Room connections](rooms.md)
