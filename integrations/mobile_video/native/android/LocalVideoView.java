package io.github.ispaure.commonutils;

import android.content.Context;
import android.graphics.Color;
import android.view.Gravity;
import android.view.ViewGroup;
import android.widget.FrameLayout;
import android.widget.RelativeLayout;
import java.util.ArrayList;
import java.util.Arrays;
import org.videolan.libvlc.LibVLC;
import org.videolan.libvlc.Media;
import org.videolan.libvlc.MediaPlayer;
import org.videolan.libvlc.interfaces.IMedia;
import org.videolan.libvlc.util.VLCVideoLayout;

/** Local, silent video with a texture-backed view for host-controlled compositing. */
public final class LocalVideoView extends FrameLayout {
    private final LibVLC runtime;
    private final MediaPlayer player;
    private final VLCVideoLayout video;
    private final boolean fillHeight;
    private double aspect;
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
        this(context, parent, path, false);
    }

    public LocalVideoView(Context context, ViewGroup parent, String path, boolean fillHeight) {
        super(context);
        this.fillHeight = fillHeight;
        setBackgroundColor(Color.BLACK);
        setImportantForAccessibility(IMPORTANT_FOR_ACCESSIBILITY_NO_HIDE_DESCENDANTS);
        setClickable(false);
        video = new VLCVideoLayout(context);
        addView(video, new FrameLayout.LayoutParams(-1, -1, Gravity.CENTER));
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
            else if (event.type == MediaPlayer.Event.Vout && event.getVoutCount() > 0) {
                pictureStatus = 1;
                if (fillHeight) readVideoAspect();
            }
        });
        player.attachViews(video, null, false, true);
        player.setVideoScale(fillHeight ? MediaPlayer.ScaleType.SURFACE_BEST_FIT : MediaPlayer.ScaleType.SURFACE_FIT_SCREEN);
        parent.addView(this, 0, new RelativeLayout.LayoutParams(-1, -1));
    }

    private void readVideoAspect() {
        IMedia.VideoTrack track = player.getCurrentVideoTrack();
        if (track == null || track.width <= 0 || track.height <= 0) return;
        double ratio = (double) track.width / track.height;
        if (track.sarNum > 0 && track.sarDen > 0) ratio *= (double) track.sarNum / track.sarDen;
        // LibVLC orientations 4 through 7 transpose the stored frame axes.
        aspect = track.orientation >= 4 && track.orientation <= 7 ? 1. / ratio : ratio;
        sizeVideo(getHeight());
    }

    @Override protected void onSizeChanged(int width, int height, int oldWidth, int oldHeight) {
        super.onSizeChanged(width, height, oldWidth, oldHeight);
        sizeVideo(height);
    }

    private void sizeVideo(int height) {
        if (!fillHeight || aspect <= 0. || height <= 0) return;
        int width = Math.max(1, (int) Math.round(height * aspect));
        FrameLayout.LayoutParams layout = (FrameLayout.LayoutParams) video.getLayoutParams();
        if (layout.width != width) {
            layout.width = width;
            video.setLayoutParams(layout);
        }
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
    public int pictureStatus() {
        if (fillHeight && aspect == 0. && pictureStatus == 1) readVideoAspect();
        return pictureStatus;
    }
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
