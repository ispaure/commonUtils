"""Decode a Pillow still frame without importing Pillow until called."""


class ImageDimensionsError(ValueError):
    """The source is too large for this decode."""


def pillow_frame(data, *, target=None, pixel_limit=None):
    """Decode pixels and retain the embedded profile of RGB/gray sources."""
    from io import BytesIO
    from PIL import Image, ImageOps

    try:
        source = Image.open(BytesIO(data))
    except Image.DecompressionBombError as error:
        raise ImageDimensionsError('Image exceeds decode dimensions.') from error
    with source:
        width, height = source.size
        if pixel_limit is not None and width * height > pixel_limit:
            raise ImageDimensionsError('Image exceeds decode dimensions.')
        if target and source.format == 'JPEG':
            orientation = source.getexif().get(274, 1)
            draft_target = target[::-1] if orientation in (5, 6, 7, 8) else target
            source.draft('RGB' if source.mode == 'RGB' else source.mode, draft_target)
        frame = ImageOps.exif_transpose(source)
        if target:
            frame.thumbnail(target, Image.Resampling.LANCZOS)
        return frame
