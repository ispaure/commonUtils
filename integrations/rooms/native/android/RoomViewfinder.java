package io.github.ispaure.commonutils;

import android.app.Activity;
import android.app.Dialog;
import android.content.Context;
import android.graphics.Color;
import android.graphics.drawable.ColorDrawable;
import android.hardware.display.DisplayManager;
import android.view.Display;
import android.view.Gravity;
import android.widget.FrameLayout;
import android.graphics.Bitmap;
import android.graphics.ImageFormat;
import android.graphics.Rect;
import android.graphics.YuvImage;
import android.graphics.BitmapFactory;
import android.graphics.Matrix;
import android.hardware.Camera;
import android.os.SystemClock;
import android.view.SurfaceHolder;
import android.view.SurfaceView;
import android.view.Window;
import android.widget.Button;
import android.widget.LinearLayout;
import android.widget.TextView;

import com.google.zxing.BinaryBitmap;
import com.google.zxing.PlanarYUVLuminanceSource;
import com.google.zxing.ReaderException;
import com.google.zxing.common.HybridBinarizer;
import com.google.zxing.qrcode.QRCodeReader;

import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.util.List;

/** A window-owned viewfinder. A single preview frame becomes an upright, bounded print in memory. */
@SuppressWarnings("deprecation")
public final class RoomViewfinder implements SurfaceHolder.Callback {
    private final Activity activity;
    private final Dialog dialog;
    private final TextView heading;
    private final Button shutter;
    private final FrameLayout scene;
    private final SurfaceView preview;
    private final DisplayManager displays;
    private final QRCodeReader scanner;
    private int frameWidth, frameHeight;
    private final DisplayManager.DisplayListener displayListener = new DisplayManager.DisplayListener() {
        public void onDisplayAdded(int id) {}
        public void onDisplayRemoved(int id) {}
        public void onDisplayChanged(int id) { updateGeometry(); }
    };
    private Camera camera;
    private int cameraId;
    private int rotation;
    private boolean finished;
    private byte[] print;
    private String error;
    private String invite;
    private long lastScan;

    public RoomViewfinder(Activity activity, String prompt, boolean scanInvite) {
        this.activity = activity;
        scanner = scanInvite ? new QRCodeReader() : null;
        displays = (DisplayManager) activity.getSystemService(Context.DISPLAY_SERVICE);
        dialog = new Dialog(activity, android.R.style.Theme_Material_NoActionBar_Fullscreen);
        dialog.requestWindowFeature(Window.FEATURE_NO_TITLE);
        scene = new FrameLayout(activity);
        scene.setBackgroundColor(Color.BLACK);
        preview = new SurfaceView(activity);
        preview.getHolder().addCallback(this);
        scene.addView(preview, new FrameLayout.LayoutParams(-1, -1, Gravity.CENTER));
        FrameLayout hud = new FrameLayout(activity);
        scene.addView(hud, new FrameLayout.LayoutParams(-1, -1));
        final int pad = Math.round(8 * activity.getResources().getDisplayMetrics().density);
        hud.setOnApplyWindowInsetsListener((v, insets) -> {
            hud.setPadding(pad + insets.getStableInsetLeft(), pad + insets.getStableInsetTop(),
                           pad + insets.getStableInsetRight(), pad + insets.getStableInsetBottom());
            return insets;
        });
        heading = new TextView(activity);
        heading.setText(prompt);
        heading.setTextSize(18);
        heading.setTextColor(Color.WHITE);
        heading.setBackgroundColor(Color.BLACK);
        heading.setGravity(Gravity.CENTER);
        heading.setPadding(pad, 0, pad, 0);
        hud.addView(heading, new FrameLayout.LayoutParams(-2, -2, Gravity.TOP | Gravity.CENTER_HORIZONTAL));
        LinearLayout controls = new LinearLayout(activity);
        controls.setGravity(Gravity.CENTER);
        Button cancel = new Button(activity);
        cancel.setText("Cancel");
        cancel.setOnClickListener(v -> close());
        controls.addView(cancel);
        shutter = new Button(activity);
        shutter.setText("Take photo");
        shutter.setTextColor(Color.WHITE);
        shutter.setBackgroundTintList(android.content.res.ColorStateList.valueOf(Color.rgb(36, 76, 62)));
        shutter.setEnabled(false);
        shutter.setOnClickListener(v -> takeFrame());
        if (scanner == null) controls.addView(shutter);
        hud.addView(controls, new FrameLayout.LayoutParams(-1, -2, Gravity.BOTTOM));
        scene.addOnLayoutChangeListener((v, l, t, r, b, ol, ot, or, ob) -> updateGeometry());
        dialog.setContentView(scene);
        dialog.setOnDismissListener(d -> {
            displays.unregisterDisplayListener(displayListener);
            release();
            finished = true;
        });
    }

    public void show() {
        dialog.show();
        dialog.getWindow().setBackgroundDrawable(new ColorDrawable(Color.BLACK));
        dialog.getWindow().setLayout(-1, -1);
        displays.registerDisplayListener(displayListener, null);
    }
    public boolean isFinished() { return finished; }
    public byte[] getPrint() { return print; }
    public String getInvite() { return invite; }
    public String getError() { return error; }
    public void setCaption(String text) { heading.setText(text); }
    public void close() { release(); finished = true; dialog.dismiss(); }

    private void release() {
        if (camera != null) {
            camera.setPreviewCallback(null);
            camera.release();
            camera = null;
        }
    }

    @Override public void surfaceCreated(SurfaceHolder holder) {
        try {
            Camera.CameraInfo info = new Camera.CameraInfo();
            for (int i = 0; i < Camera.getNumberOfCameras(); i++) {
                Camera.getCameraInfo(i, info);
                if (info.facing == Camera.CameraInfo.CAMERA_FACING_BACK) { cameraId = i; break; }
            }
            camera = Camera.open(cameraId);
            Camera.Parameters params = camera.getParameters();
            params.setPreviewFormat(ImageFormat.NV21);
            // Choose a phone-readable frame without allocating a full sensor bitmap.
            Camera.Size best = null;
            for (Camera.Size size : params.getSupportedPreviewSizes()) {
                if (size.width > 1280 || size.height > 1280) continue;
                if (best == null || size.width * size.height > best.width * best.height) best = size;
            }
            if (best == null) throw new IllegalStateException("No bounded preview");
            frameWidth = best.width;
            frameHeight = best.height;
            params.setPreviewSize(frameWidth, frameHeight);
            List<String> flashes = params.getSupportedFlashModes();
            if (flashes != null && flashes.contains(Camera.Parameters.FLASH_MODE_OFF))
                params.setFlashMode(Camera.Parameters.FLASH_MODE_OFF);
            else if (params.getFlashMode() != null && !Camera.Parameters.FLASH_MODE_OFF.equals(params.getFlashMode()))
                throw new IllegalStateException("Flash cannot be disabled");
            List<String> focus = params.getSupportedFocusModes();
            if (focus != null && focus.contains(Camera.Parameters.FOCUS_MODE_CONTINUOUS_PICTURE))
                params.setFocusMode(Camera.Parameters.FOCUS_MODE_CONTINUOUS_PICTURE);
            camera.setParameters(params);
            camera.setPreviewDisplay(holder);
        } catch (IOException | RuntimeException e) {
            error = "The camera could not open. Check camera access and try again.";
            close();
        }
    }
    @Override public void surfaceChanged(SurfaceHolder holder, int format, int width, int height) {
        if (camera == null || finished) return;
        try {
            camera.stopPreview();
            updateGeometry();
            camera.startPreview();
            if (scanner == null) shutter.setEnabled(true);
            else camera.setPreviewCallback(this::scanFrame);
        } catch (RuntimeException e) {
            error = "Camera preview unavailable.";
            close();
        }
    }
    private void updateGeometry() {
        if (finished || camera == null || frameWidth == 0 || scene.getWidth() == 0) return;
        Camera.CameraInfo info = new Camera.CameraInfo();
        Camera.getCameraInfo(cameraId, info);
        Display display = scene.getDisplay();
        if (display == null) return;
        int degrees = display.getRotation() * 90;
        boolean front = info.facing == Camera.CameraInfo.CAMERA_FACING_FRONT;
        rotation = front ? (info.orientation + degrees) % 360 : (info.orientation - degrees + 360) % 360;
        camera.setDisplayOrientation(front ? (360 - rotation) % 360 : rotation);
        int width = rotation % 180 == 0 ? frameWidth : frameHeight;
        int height = rotation % 180 == 0 ? frameHeight : frameWidth;
        double scale = Math.max((double) scene.getWidth() / width, (double) scene.getHeight() / height);
        FrameLayout.LayoutParams params = (FrameLayout.LayoutParams) preview.getLayoutParams();
        int w = (int) Math.ceil(scale * width), h = (int) Math.ceil(scale * height);
        if (params.width != w || params.height != h) {
            params.width = w;
            params.height = h;
            preview.setLayoutParams(params);
        }
    }
    @Override public void surfaceDestroyed(SurfaceHolder holder) { release(); }

    private void scanFrame(byte[] frame, Camera source) {
        long now = SystemClock.elapsedRealtime();
        if (finished || camera != source || frame == null || now - lastScan < 175) return;
        lastScan = now;
        PlanarYUVLuminanceSource image = new PlanarYUVLuminanceSource(
            frame, frameWidth, frameHeight, 0, 0, frameWidth, frameHeight, false);
        try {
            invite = scanner.decode(new BinaryBitmap(new HybridBinarizer(image))).getText();
        } catch (ReaderException unreadable) {
            try {
                invite = scanner.decode(new BinaryBitmap(new HybridBinarizer(image.invert()))).getText();
            } catch (ReaderException unreadableInverted) {
                return;
            }
        } finally {
            scanner.reset();
        }
        close();
    }

    private void takeFrame() {
        if (camera == null) return;
        shutter.setEnabled(false);
        try {
            camera.setOneShotPreviewCallback((frame, source) -> {
                if (camera != source || finished) return;
                try {
                    Camera.Size size = source.getParameters().getPreviewSize();
                    ByteArrayOutputStream jpeg = new ByteArrayOutputStream();
                    YuvImage image = new YuvImage(frame, ImageFormat.NV21, size.width, size.height, null);
                    image.compressToJpeg(new Rect(0, 0, size.width, size.height), 90, jpeg);
                    byte[] pixels = jpeg.toByteArray();
                    Bitmap bitmap = BitmapFactory.decodeByteArray(pixels, 0, pixels.length);
                    float scale = Math.min(1f, 640f / Math.max(size.width, size.height));
                    Matrix transform = new Matrix();
                    transform.setScale(scale, scale);
                    transform.postRotate(rotation);
                    Bitmap small = Bitmap.createBitmap(bitmap, 0, 0, size.width, size.height, transform, true);
                    ByteArrayOutputStream png = new ByteArrayOutputStream();
                    small.compress(Bitmap.CompressFormat.PNG, 100, png);
                    print = png.toByteArray();
                } catch (RuntimeException e) {
                    error = "The camera frame was unavailable. Retake the photo.";
                } finally { close(); }
            });
        } catch (RuntimeException e) {
            error = "The camera frame was unavailable. Retake the photo.";
            close();
        }
    }
}
