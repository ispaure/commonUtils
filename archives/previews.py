"""Bounded archive text/image decoding; no launching, prompts or GUI objects."""

# ----------------------------------------------------------------------------------------------------------------------
# AUTHORSHIP INFORMATION - THIS FILE BELONGS TO MARC-ANDRE VOYER HELPER FUNCTIONS CODEBASE

__author__ = 'Marc-André Voyer'
__copyright__ = 'Copyright (C) 2020-2026, Marc-André Voyer'
__license__ = "MIT License"
__maintainer__ = 'Marc-André Voyer'
__email__ = 'marcandre.voyer@gmail.com'
__status__ = 'Production'

# ----------------------------------------------------------------------------------------------------------------------

from codecs import getincrementaldecoder
from ..runtime.operations import check_cancelled
from .reading import reader, _members, _name, _stream


def preview(path, name, *, password=None, progress=lambda *args: None, cancelled=lambda: False):
    """Read at most 256 KiB; never execute or launch an archive member."""
    with reader(path, password) as (archive, is_zip):
        item = next(item for item in _members(archive, is_zip) if _name(item, is_zip) == name)
        check_cancelled(cancelled)
        with _stream(archive, item, is_zip) as stream:
            data = stream.read(256 * 1024 + 1)
    truncated = len(data) > 256 * 1024
    data = data[:256 * 1024]
    if b'\x00' in data:
        return 'Binary file. Extract this entry to open it in another application.'
    try:
        text = getincrementaldecoder('utf-8-sig')().decode(data, final=not truncated)
    except UnicodeDecodeError:
        return 'Preview is available for UTF-8 text. Extract this entry to open it.'
    return text + ('\n\n[Preview limited to 256 KiB]' if truncated else '')


def preview_image(path, name, *, password=None, progress=lambda *args: None, cancelled=lambda: False):
    """Decode one bounded image frame into a thumbnail for the GUI thread."""
    from io import BytesIO
    from ..formats.image_frames import ImageDimensionsError, pillow_frame
    with reader(path, password) as (archive, is_zip):
        item = next(item for item in _members(archive, is_zip) if _name(item, is_zip) == name)
        size = item.file_size if is_zip else item.size
        if size > 16 * 1024 * 1024:
            return 'Image preview is limited to 16 MiB. Extract this file to open it.'
        with _stream(archive, item, is_zip) as stream:
            data = stream.read(16 * 1024 * 1024 + 1)
    check_cancelled(cancelled)
    if len(data) > 16 * 1024 * 1024:
        return 'Image preview is limited to 16 MiB. Extract this file to open it.'
    try:
        with pillow_frame(data, target=(1000, 1000), pixel_limit=25_000_000) as frame, BytesIO() as output:
            with frame.convert('RGBA') as image:
                image.save(output, format='PNG')
            result = output.getvalue()
    except ImageDimensionsError:
        return 'Image preview is limited to 25 megapixels. Extract this file to open it.'
    check_cancelled(cancelled)
    return result
