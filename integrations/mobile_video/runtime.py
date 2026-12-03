"""Native VLC video-only playback and optional OS audio analysis for local files."""

from array import array
import sys

from . import AVI_HEADER_BYTES, avi_uses_xvid


def _xvid(path):
    if path.suffix.lower() != ".avi":
        return False
    with path.open("rb") as stream:
        return avi_uses_xvid(stream.read(AVI_HEADER_BYTES))


def probe_video(path, context=None):
    """Return seconds (0 when unknown) or -1 when no video track can be opened."""
    if sys.platform == "ios":
        from rubicon.objc import ObjCClass

        return float(ObjCClass("CULocalVideoView").probePath_xvid_(str(path), _xvid(path)))
    from io.github.ispaure.commonutils import LocalVideoView

    return float(LocalVideoView.probePath(context, str(path)))


def audio_envelope(path, rate, limit):
    if sys.platform == "ios":
        from rubicon.objc import ObjCClass
        from toga_iOS.images import nsdata_to_bytes

        data = ObjCClass("CULocalVideoView").audioEnvelopeAtPath_rate_limit_(str(path), rate, limit)
        return array("f", nsdata_to_bytes(data)) if data is not None else ()
    from io.github.ispaure.commonutils import MediaAudioEnvelope

    return MediaAudioEnvelope.read(str(path), rate, limit)


class PictureView:
    """Mount a mute-only picture in an existing host. Use on its UI thread."""

    def __init__(self, path, parent, context=None, *, fill_height=False):
        self.ios = sys.platform == "ios"
        if self.ios:
            from rubicon.objc import ObjCClass

            view = ObjCClass("CULocalVideoView").alloc()
            self.native = view.initWithPath_xvid_fillHeight_(str(path), _xvid(path), fill_height)
            if self.native is None:
                raise ValueError("Could not open the video.")
            self.native.frame = parent.bounds
            self.native.alpha = 0.
            parent.insertSubview_atIndex_(self.native, 0)
        else:
            from io.github.ispaure.commonutils import LocalVideoView

            self.native = LocalVideoView(context, parent, str(path), fill_height)
            self.native.setAlpha(0.)

    @property
    def status(self):
        """-1 on error, 0 before pictures, 1 with output, 2 at the end."""
        return int(self.native.pictureStatus())

    @property
    def time(self):
        return self.native.timeMilliseconds() / 1000.

    @property
    def duration(self):
        return float(self.native.durationSeconds())

    def seek(self, seconds):
        milliseconds = round(max(0., seconds) * 1000)
        if self.ios:
            self.native.seekToMilliseconds_(milliseconds)
        else:
            self.native.seekToMilliseconds(milliseconds)

    def run(self, playing):
        if self.ios:
            self.native.runVideo_(playing)
        else:
            self.native.runVideo(playing)

    def visible(self, visible):
        if self.ios:
            self.native.alpha = float(visible)
        else:
            self.native.setAlpha(float(visible))

    def close(self):
        self.native.close()
