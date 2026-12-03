# Mobile video

`commonUtils.integrations.mobile_video` exports the local video extension set,
the Android LibVLC dependency, the Apple VLCKit revision, and a bounded Xvid
AVI header check. Build tooling can link the pinned VLCKit product into an Xcode
app and add the Android runtime to Gradle. Both consumers can use these pins
while supplying their own playback interfaces.

`runtime.probe_video(path, context)` inspects a local file on a worker and
returns its duration in seconds, zero for unknown duration or -1 for a missing
video track. On Android pass a Context. The extension list admits candidates
for probing and the decoder determines whether each stream can play.

`runtime.PictureView(path, parent, context, fill_height=False)` is a silent native picture surface
for a host-controlled media clock. Create, run, pause, seek and close it on
the UI thread. The host retains the view, supplies a native parent, handles
open, picture, end and failure states, and chooses visibility and layout.
The native inputs disable audio and subtitles before starting playback.
Set `fill_height=True` to fit the parent's height while preserving the clip's
proportions. The centered picture may crop at the sides or leave side bars.

`runtime.audio_envelope(path, rate, limit)` uses the platform's PCM decoder
to return a bounded, time-aligned RMS envelope for optional matching.
An empty result or decoder error leaves matching to the caller. VLC picture
playback and the operating system's audio format support are independent.

[Integrations](integrations.md)
