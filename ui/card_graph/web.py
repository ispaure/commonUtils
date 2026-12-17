"""Load the Canvas 2D card renderer as a packaged classic browser script."""

from functools import lru_cache
import json
from pkgutil import get_data

from .geometry import CARD_RADIUS, PORTS


@lru_cache(maxsize=1)
def canvas_script():
    data = get_data(__package__, 'canvas.js')
    if data is None:
        raise ValueError('The packaged card canvas renderer is unavailable.')
    options = json.dumps({'ports': dict(PORTS), 'radius': CARD_RADIUS}, separators=(',', ':'))
    return data.decode('utf-8').replace('/*CARD_OPTIONS*/null', options, 1)
