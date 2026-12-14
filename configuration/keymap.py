"""Read immutable shortcut declarations from a packaged INI resource."""

from configparser import ConfigParser
from functools import cache
from importlib.resources import files
from types import MappingProxyType


@cache
def read_keymap(package, section):
    config = ConfigParser(interpolation=None)
    config.optionxform = str
    config.read_string(files(package).joinpath('keymaps.ini').read_text(encoding='utf-8'))
    return MappingProxyType(dict(config[section]))
