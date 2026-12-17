"""Qt raster input with an optional application-supplied decoder."""

from .. import pyside as qt

_decoder = None


def install_raster_decoder(decoder):
    """Install a process-wide callable accepting data, target and pixel_limit."""
    global _decoder
    _decoder = decoder


def raster_image(data, *, target=None, pixel_limit=None):
    if _decoder is not None:
        return _decoder(data, target=target, pixel_limit=pixel_limit)
    buffer = qt.QBuffer()
    buffer.setData(qt.QByteArray(data))
    buffer.open(qt.QIODevice.OpenModeFlag.ReadOnly)
    reader = qt.QImageReader(buffer)
    reader.setAutoTransform(True)
    if pixel_limit is not None or target is not None:
        dimensions = reader.size()
        if not dimensions.isValid() or (pixel_limit is not None
                                       and dimensions.width() * dimensions.height() > pixel_limit):
            return qt.QImage()
        if target is not None:
            reader.setScaledSize(dimensions.scaled(qt.QSize(*target), qt.Qt.AspectRatioMode.KeepAspectRatio))
    return reader.read()


def raster_pixmap(data):
    return qt.QPixmap.fromImage(raster_image(data))
