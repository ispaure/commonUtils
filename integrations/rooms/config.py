"""Per-app online settings: the relay address and the web page that wraps shared invites.

commonUtils ships no relay or invite host. Each app declares its own values as
Build Manager project settings (``online.relay_address`` and ``online.invite_web``
in its ``build-project.json``). The app's build writes the effective values into
the packaged app as ``online_relay.json``; a development run without a build reads
the same declared defaults from the checkout's ``build-project.json``. Environment
variables override both for a single run.
"""

from dataclasses import dataclass
from importlib.resources import files
import json
import os
from pathlib import Path
from urllib.parse import urlsplit


SETTINGS_FILE = "online_relay.json"
PROJECT_FILE = "build-project.json"
RELAY_SETTING = "online.relay_address"
INVITE_WEB_SETTING = "online.invite_web"
# A development checkout keeps the package a few folders below build-project.json.
PROJECT_SEARCH_DEPTH = 4


def invite_page(url):
    """Normalize an HTTPS invite page to the ``https://host/path#`` prefix of a shared invite."""
    if not isinstance(url, str) or not url.strip():
        raise ValueError("Enter the HTTPS page that opens shared invites.")
    page = urlsplit(url.strip())
    if (page.scheme != "https" or not page.hostname or page.username or page.password or page.query
            or not page.path.startswith("/") or page.path == "/" or page.fragment):
        raise ValueError("Enter the HTTPS page that opens shared invites, such as https://relay.example/join.")
    return f"https://{page.netloc}{page.path}#"


@dataclass(frozen=True)
class RoomSettings:
    """An app's relay address (``wss://`` URL or ``host[:port]``) and invite page; either may be empty."""

    relay_address: str = ""
    invite_web: str = ""

    def __post_init__(self):
        if self.relay_address:
            from .relay import RelayEndpoint

            RelayEndpoint.parse(self.relay_address)
        if self.invite_web:
            invite_page(self.invite_web)

    @property
    def relay(self):
        """The parsed relay endpoint, or None when online play is off for this build."""
        if not self.relay_address:
            return None
        from .relay import RelayEndpoint

        return RelayEndpoint.parse(self.relay_address)

    @property
    def invite_prefix(self):
        """``https://host/path#``, the text a shared invite starts with, or empty."""
        return invite_page(self.invite_web) if self.invite_web else ""

    @property
    def invite_route(self):
        """``(host, path)`` for an Android verified-link intent filter, or None."""
        if not self.invite_web:
            return None
        page = urlsplit(self.invite_prefix)
        return page.hostname, page.path

    def overridden(self, *, relay_variable=None, web_variable=None, environ=None):
        environ = os.environ if environ is None else environ
        return RoomSettings(environ.get(relay_variable or "", "") or self.relay_address,
                            environ.get(web_variable or "", "") or self.invite_web)

    def to_json(self):
        return json.dumps({"address": self.relay_address, "invite_web": self.invite_web}, indent=2) + "\n"

    @classmethod
    def from_json(cls, text):
        data = json.loads(text)
        if not isinstance(data, dict):
            raise ValueError(f"{SETTINGS_FILE} must hold a JSON object.")
        return cls(str(data.get("address") or ""), str(data.get("invite_web") or ""))

    @classmethod
    def from_project(cls, values):
        """Effective Build Manager values (``BUILD_MANAGER_SETTINGS``) or a project's declared settings."""
        def value(name):
            entry = values.get(name, "")
            return str((entry.get("value", "") if isinstance(entry, dict) else entry) or "")

        return cls(value(RELAY_SETTING), value(INVITE_WEB_SETTING))


def project_defaults(start):
    """Room settings declared in the nearest ``build-project.json`` above ``start``, if any."""
    folder = Path(start).resolve()
    for candidate in (folder, *folder.parents[:PROJECT_SEARCH_DEPTH]):
        project = candidate / PROJECT_FILE
        if project.is_file():
            try:
                declared = json.loads(project.read_text(encoding="utf-8")).get("settings", {})
            except (OSError, ValueError):
                return RoomSettings()
            return RoomSettings.from_project(declared) if isinstance(declared, dict) else RoomSettings()
    return RoomSettings()


def load_room_settings(package, *, relay_variable=None, web_variable=None, environ=None):
    """Settings for ``package``: the packaged file, else the checkout's declared defaults, then env overrides."""
    resource = files(package).joinpath(SETTINGS_FILE)
    if resource.is_file():
        settings = RoomSettings.from_json(resource.read_text(encoding="utf-8"))
    else:
        try:
            folder = Path(str(files(package)))
        except TypeError:
            folder = None
        settings = project_defaults(folder) if folder is not None and folder.is_dir() else RoomSettings()
    return settings.overridden(relay_variable=relay_variable, web_variable=web_variable, environ=environ)


def build_room_settings(values, *, relay_variable=None, web_variable=None, environ=None):
    """The settings a build writes: Build Manager values with the same environment overrides as a run."""
    return RoomSettings.from_project(values).overridden(relay_variable=relay_variable, web_variable=web_variable,
                                                        environ=environ)


def write_room_settings(package_folder, settings):
    """Write ``online_relay.json`` into a build's copy of the app package and return its path."""
    path = Path(package_folder) / SETTINGS_FILE
    path.write_text(settings.to_json(), encoding="utf-8")
    return path
