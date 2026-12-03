package io.github.ispaure.commonutils;

import android.content.Context;
import android.graphics.Color;
import android.view.ViewGroup;
import android.widget.RelativeLayout;
import java.util.ArrayList;
import java.util.Arrays;
import org.videolan.libvlc.LibVLC;
import org.videolan.libvlc.Media;
import org.videolan.libvlc.MediaPlayer;
import org.videolan.libvlc.interfaces.IMedia;
import org.videolan.libvlc.util.VLCVideoLayout;

/** Local, silent video with a texture-backed view for host-controlled compositing. */
public final class LocalVideoView extends VLCVideoLayout {
    private final LibVLC runtime;
    private final MediaPlayer player;
    private int pictureStatus;
    private boolean closed;

    private static LibVLC silentRuntime(Context context) {
        return new LibVLC(context, new ArrayList<>(Arrays.asList(
            "--quiet", "--no-audio", "--no-spu", "--no-video-title-show", "--file-caching=150"
        )));
    }

    public static double probePath(Context context, String path) {
        LibVLC vlc = silentRuntime(context);
        try {
            Media media = new Media(vlc, path);
            try {
                if (!media.parse()) return -1.;
                for (int i = 0; i < media.getTrackCount(); i++) {
                    IMedia.Track track = media.getTrack(i);
                    if (track != null && track.type == IMedia.Track.Type.Video)
                        return Math.max(0., media.getDuration() / 1000.);
                }
                return -1.;
            } finally {
                media.release();
            }
        } finally {
            vlc.release();
        }
    }

    public LocalVideoView(Context context, ViewGroup parent, String path) {
        super(context);
        setBackgroundColor(Color.BLACK);
        setImportantForAccessibility(IMPORTANT_FOR_ACCESSIBILITY_NO_HIDE_DESCENDANTS);
        setClickable(false);
        runtime = silentRuntime(context);
        player = new MediaPlayer(runtime);
        Media media = new Media(runtime, path);
        try {
            media.setHWDecoderEnabled(true, false);
            media.addOption(":no-audio");
            media.addOption(":no-spu");
            player.setMedia(media);
        } finally {
            media.release();
        }
        player.setEventListener(event -> {
            if (event.type == MediaPlayer.Event.EncounteredError) pictureStatus = -1;
            else if (event.type == MediaPlayer.Event.EndReached) pictureStatus = 2;
            else if (event.type == MediaPlayer.Event.Vout && event.getVoutCount() > 0) pictureStatus = 1;
        });
        player.attachViews(this, null, false, true);
        player.setVideoScale(MediaPlayer.ScaleType.SURFACE_FIT_SCREEN);
        parent.addView(this, 0, new RelativeLayout.LayoutParams(-1, -1));
    }

    public void runVideo(boolean run) {
        if (run) {
            if (pictureStatus == 2) pictureStatus = 0;
            player.play();
        } else {
            player.pause();
        }
    }
    public void seekToMilliseconds(long time) {
        if (player.isSeekable()) player.setTime(time);
    }
    public long timeMilliseconds() { return player.getTime(); }
    public double durationSeconds() { return player.getLength() / 1000.; }
    public int pictureStatus() { return pictureStatus; }
    public void close() {
        if (closed) return;
        closed = true;
        player.setEventListener(null);
        player.stop();
        player.detachViews();
        player.release();
        runtime.release();
        if (getParent() instanceof ViewGroup) ((ViewGroup) getParent()).removeView(this);
    }
}
