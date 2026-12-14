# External applications

Import from `commonUtils.integrations.applications`. Implementation and public exports live in
[`__init__.py`](../../../../../integrations/applications/__init__.py).

Public entry points: `App`, `DiskApp`, `StoreApp`, `Flatpak`, `ensure_executable`, `AppImage`, `validate_exec`, `set_app_executable_permissions`, `open_uri`, `is_process_running`

[Library overview](../../../overview.md).

## API behavior

| Entry point | Purpose |
| --- | --- |
| `set_app_executable_permissions` | For macOS, gets the run permissions for a given .app by entering chmod +x in the terminal. |
| `open_uri` | Open a URI using the operating system's registered protocol handler. On Linux the handler starts in its own session so it outlives the caller. |
| `is_process_running(name, command_line_markers=())` | Report whether a process called `name` runs: `tasklist` image `<name>.exe` on Windows, exact `pgrep -x` on macOS, case-insensitive `/proc/<pid>/comm` on Linux plus any command line containing a marker (such as a Flatpak application ID). Probe failures report `False`. |

Application and URI launch adapters remain desktop-only. On iOS/Android they
raise `runtime.platform.capabilities.UnsupportedCapabilityError` before executing
an external application. The host must provide a verified mobile adapter in a
future integration; no desktop executable is selected as a fallback.
